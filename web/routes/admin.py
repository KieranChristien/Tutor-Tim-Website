from datetime import datetime, timezone

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_limiter.util import get_remote_address
from flask_login import current_user
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from web import db, limiter
from web.config.decorators import sensitive_token_response_headers, user_role_required
from web.forms.admin import (
    AdminStudentSearchForm,
    LessonTypeDeleteForm,
    LessonTypeForm,
    LessonTypeStatusForm,
    PackageDeleteForm,
    PackageForm,
    PackageStatusForm,
    StudentStatusForm,
)
from web.forms.student import AccountForm
from web.models import Lesson, Package, StudentPackage
from web.models.lesson import LessonStatus, LessonType
from web.models.user import User, UserRole
from web.services.admin.lesson_types import (
    LessonTypeActiveError,
    LessonTypeNameConflictError,
    LessonTypeNotFoundError,
    LessonTypeRelationshipError,
    LessonTypeUnchangedError,
    create_lesson_type as create_lesson_type_record,
    delete_lesson_type as delete_lesson_type_record,
    list_lesson_types,
    set_lesson_type_active,
    update_lesson_type as update_lesson_type_record,
)
from web.services.admin.packages import (
    PackageActiveError,
    PackageConcurrentUpdateError,
    PackageLessonTypeAvailabilityError,
    PackageLessonTypeNotFoundError,
    PackageNameConflictError,
    PackageNotFoundError,
    PackageRelationshipError,
    PackageUnchangedError,
    create_package as create_package_record,
    delete_package as delete_package_record,
    list_packages,
    set_package_active,
    update_package as update_package_record,
)
from web.services.audit import record_user_audit_event
from web.services.database import commit_session, get_constraint_name
from web.services.admin.students import (
    StudentNotFoundError,
    StudentStatusError,
    StudentStatusUnchangedError,
    set_student_active, query_students,
)

admin = Blueprint('admin', __name__, url_prefix="/admin")


# ==================================================
# DASHBOARD
# ==================================================

@admin.get("/")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def dashboard():
    """Display an operational overview for administrators."""

    now = datetime.now(timezone.utc)

    metrics = {
        "active_students": db.session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.role == UserRole.STUDENT,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                User.anonymized_at.is_(None),
            ),
        ) or 0,

        "upcoming_booked_lessons": db.session.scalar(
            select(func.count())
            .select_from(Lesson)
            .where(
                Lesson.status == LessonStatus.BOOKED,
                Lesson.start_at >= now,
                Lesson.archived_at.is_(None),
            ),
        ) or 0,

        "active_lesson_types": db.session.scalar(
            select(func.count())
            .select_from(LessonType)
            .where(
                LessonType.is_active.is_(True),
            ),
        ) or 0,

        "active_packages": db.session.scalar(
            select(func.count())
            .select_from(Package)
            .where(
                Package.is_active.is_(True),
            ),
        ) or 0,
    }

    return render_template(
        "admin/dashboard.html",
        metrics=metrics,
    )


# ==================================================
# ADMINISTRATOR ACCOUNT
# ==================================================

@admin.route(
    "/account",
    methods=["GET", "POST"],
)
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def account():
    form = AccountForm()

    if not form.is_submitted():
        form.name.data = current_user.name
        form.timezone.data = current_user.timezone

    if form.validate_on_submit():

        old_values = {
            "name": current_user.name,
            "timezone": current_user.timezone,
        }

        new_values = {
            "name": form.name.data,
            "timezone": form.timezone.data,
        }

        changed_fields = [
            field
            for field, old_value in old_values.items()
            if old_value != new_values[field]
        ]

        if not changed_fields:
            return redirect(
                url_for("admin.account"),
                code=303,
            )

        current_user.name = form.name.data
        current_user.timezone = form.timezone.data

        record_user_audit_event(
            actor=current_user,
            action="administrator.profile_updated",
            entity_type="user",
            entity_id=current_user.id,
            old_values=old_values,
            new_values=new_values,
        )

        if commit_session(
                success_message="Administrator account updated.",
                debug_message=(
                        "Failed to commit successful administrator account update and "
                        "audit event."
                ),
        ):
            current_app.logger.info(
                "Administrator account update successful. user_id=%s, "
                "changed_fields=%s",
                current_user.id,
                ",".join(changed_fields),
            )

            return redirect(
                url_for("admin.account"),
                code=303,
            )

    return render_template(
        "admin/account.html",
        form=form,
    )


# ==================================================
# STUDENT MANAGEMENT
# ==================================================

def _get_student(student_id: int) -> User | None:
    return db.session.scalar(
        select(User)
        .where(
            User.id == student_id,
            User.role == UserRole.STUDENT,
            User.deleted_at.is_(None),
            User.anonymized_at.is_(None),
        ),
    )


def _render_student_detail(
    student: User,
    status_form: StudentStatusForm,
    *,
    status_code: int = 200,
):
    lesson_count = (
        db.session.scalar(
            select(func.count())
            .select_from(Lesson)
            .where(
                Lesson.student_id == student.id,
                Lesson.archived_at.is_(None),
            ),
        ) or 0
    )

    package_count = (
        db.session.scalar(
            select(func.count())
            .select_from(StudentPackage)
            .where(
                StudentPackage.student_id == student.id,
            ),
        ) or 0
    )

    return render_template(
        "admin/students/detail.html",
        student=student,
        status_form=status_form,
        lesson_count=lesson_count,
        package_count=package_count,
    ), status_code


@admin.get("/students")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def students():
    form = AdminStudentSearchForm(
        formdata=request.args,
    )

    # Validate GET parameters explicitly.
    if not form.validate():
        abort(400)

    query = (form.q.data or "").strip()
    status = form.status.data or "all"

    # Parse the page number.
    try:
        requested_page = int(
            request.args.get("page", "1"),
        )
    except (TypeError, ValueError):
        abort(400)

    try:
        student_records, pagination = query_students(
            requested_page=requested_page,
            query=query,
            status=status,
        )

    except (TypeError, ValueError):
        abort(400)

    return render_template(
        "admin/students/index.html",
        form=form,
        students=student_records,

        query=query,
        status=status,

        pagination=pagination,
    )


@admin.get("/students/<int(min=1):student_id>")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def student_detail(student_id: int):
    student = _get_student(student_id)

    if student is None:
        abort(404)

    return _render_student_detail(
        student,
        StudentStatusForm(),
    )


def _change_student_status(
    student_id: int,
    *,
    is_active: bool,
):
    """Change a student's account status."""

    form = StudentStatusForm()

    if not form.validate_on_submit():
        student = _get_student(student_id)

        if student is None:
            abort(404)

        return _render_student_detail(
            student,
            form,
            status_code=400,
        )

    try:
        set_student_active(
            student_id,
            is_active=is_active,
            actor=current_user,
            reason=form.reason.data,
        )

    except (TypeError, ValueError):
        db.session.rollback()
        abort(400)

    except StudentNotFoundError:
        db.session.rollback()
        abort(404)

    except StudentStatusUnchangedError:
        db.session.rollback()

        flash(
            "The student already has the requested account status.",
            "notice",
        )

        return redirect(
            url_for(
                "admin.student_detail",
                student_id=student_id,
            ),
            code=303,
        )

    except StudentStatusError as error:
        db.session.rollback()

        current_app.logger.warning(
            "Student status change rejected. student_id=%s "
            "actor_user_id=%s requested_is_active=%s error_type=%s",
            student_id,
            current_user.id,
            is_active,
            type(error).__name__,
        )

        flash(
            "Unable to update the student's account status. Please try again.",
            "error",
        )

        return redirect(
            url_for(
                "admin.student_detail",
                student_id=student_id,
            ),
            code=303,
        )

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Student status change failed. student_id=%s actor_user_id=%s",
            student_id,
            current_user.id,
        )

        flash(
            "Unable to update the student's account status. Please try again.",
            "error",
        )

        return redirect(
            url_for(
                "admin.student_detail",
                student_id=student_id,
            ),
            code=303,
        )

    if commit_session(
            success_message=(
                    "Student account activated."
                    if is_active
                    else "Student account deactivated."
            ),
            debug_message=(
                    "Failed to commit successful student account activation."
                    if is_active
                    else "Failed to commit successful student account deactivation."
            ),
    ):
        current_app.logger.info(
            "Student account %s successfully. student_id=%s actor_user_id=%s",
            "activated" if is_active else "deactivated",
            student_id,
            current_user.id,
        )

    return redirect(
        url_for(
            "admin.student_detail",
            student_id=student_id,
        ),
        code=303,
    )


@admin.post(
    "/students/<int(min=1):student_id>/activate",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def activate_student(student_id: int):

    return _change_student_status(
        student_id,
        is_active=True,
    )


@admin.post(
    "/students/<int(min=1):student_id>/deactivate",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def deactivate_student(student_id: int):

    return _change_student_status(
        student_id,
        is_active=False,
    )


# ==================================================
# LESSON TYPE MANAGEMENT
# ==================================================

def _is_lesson_type_name_conflict(
    error: IntegrityError,
) -> bool:
    """Check whether an integrity error concerns the unique name."""

    return get_constraint_name(error) == "lesson_types_name_key"


def _render_lesson_type_form(
    form: LessonTypeForm,
    *,
    lesson_type: LessonType | None = None,
    status_code: int = 200,
):
    return render_template(
        "admin/lesson_types/form.html",
        form=form,
        lesson_type=lesson_type,
    ), status_code


@admin.get("/lesson-types")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def lesson_types():
    """Display all lesson types."""

    return render_template(
        "admin/lesson_types/index.html",
        lesson_types=list_lesson_types(),
        status_form=LessonTypeStatusForm(),
        delete_form=LessonTypeDeleteForm(),
    )


@admin.get("/lesson-types/new")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def new_lesson_type():
    """Display the lesson type creation form."""

    return _render_lesson_type_form(
        LessonTypeForm(),
    )


@admin.post("/lesson-types/new")
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def create_lesson_type():
    """Create a lesson type."""

    form = LessonTypeForm()

    if not form.validate_on_submit():
        return _render_lesson_type_form(
            form,
            status_code=400,
        )

    try:
        lesson_type = create_lesson_type_record(
            name=form.name.data,
            description=form.description.data,
            duration_minutes=form.duration_minutes.data,
            slot_interval_minutes=form.slot_interval_minutes.data,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except LessonTypeNameConflictError:
        db.session.rollback()

        form.name.errors.append(
            "A lesson type with this name already exists.",
        )

        return _render_lesson_type_form(
            form,
            status_code=409,
        )

    except IntegrityError as error:
        is_name_conflict = _is_lesson_type_name_conflict(error)

        db.session.rollback()

        if is_name_conflict:
            form.name.errors.append(
                "A lesson type with this name already exists.",
            )

            return _render_lesson_type_form(
                form,
                status_code=409,
            )

        current_app.logger.exception(
            "Lesson type creation failed due to an integrity violation.",
        )

        flash(
            "Unable to create the lesson type. Please try again.",
            "error",
        )

        return _render_lesson_type_form(
            form,
            status_code=500,
        )

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Lesson type creation failed.",
        )

        flash(
            "Unable to create the lesson type. Please try again.",
            "error",
        )

        return _render_lesson_type_form(
            form,
            status_code=500,
        )

    if not commit_session(
            success_message="Lesson type created successfully.",
            debug_message="Failed to commit successfully created lesson type.",
    ):
        return _render_lesson_type_form(
            form,
            status_code=500,
        )

    current_app.logger.info(
        "Lesson type creation successful. lesson_type_id=%s, actor_user_id=%s",
        lesson_type.id,
        current_user.id,
    )

    return redirect(
        url_for("admin.lesson_types"),
        code=303,
    )


@admin.get("/lesson-types/<int(min=1):lesson_type_id>/edit")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def edit_lesson_type(lesson_type_id: int):
    """Display the lesson type editing form."""

    lesson_type = db.session.get(
        LessonType,
        lesson_type_id,
    )

    if lesson_type is None:
        abort(404)

    form = LessonTypeForm(
        obj=lesson_type,
    )

    return _render_lesson_type_form(
        form,
        lesson_type=lesson_type,
    )


@admin.post("/lesson-types/<int(min=1):lesson_type_id>/edit")
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def update_lesson_type(lesson_type_id: int):
    """Update an existing lesson type."""

    lesson_type = db.session.get(
        LessonType,
        lesson_type_id,
    )

    if lesson_type is None:
        abort(404)

    form = LessonTypeForm()

    if not form.validate_on_submit():
        return _render_lesson_type_form(
            form,
            lesson_type=lesson_type,
            status_code=400,
        )

    try:
        update_lesson_type_record(
            lesson_type_id,
            name=form.name.data,
            description=form.description.data,
            duration_minutes=form.duration_minutes.data,
            slot_interval_minutes=form.slot_interval_minutes.data,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except LessonTypeNotFoundError:
        db.session.rollback()
        abort(404)

    except LessonTypeNameConflictError:
        db.session.rollback()

        form.name.errors.append(
            "A lesson type with this name already exists.",
        )

        return _render_lesson_type_form(
            form,
            lesson_type=lesson_type,
            status_code=409,
        )

    except LessonTypeUnchangedError:
        db.session.rollback()

        flash(
            "No changes were made to the lesson type.",
            "notice",
        )

        return redirect(
            url_for("admin.lesson_types"),
            code=303,
        )

    except IntegrityError as error:
        is_name_conflict = _is_lesson_type_name_conflict(error)

        db.session.rollback()

        if is_name_conflict:
            form.name.errors.append(
                "A lesson type with this name already exists.",
            )

            return _render_lesson_type_form(
                form,
                lesson_type=lesson_type,
                status_code=409,
            )

        current_app.logger.exception(
            "Lesson type update failed due to an integrity violation.",
        )

        flash(
            "Unable to update the lesson type. Please try again.",
            "error",
        )

        return _render_lesson_type_form(
            form,
            lesson_type=lesson_type,
            status_code=500,
        )

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Lesson type update failed.",
        )

        flash(
            "Unable to update the lesson type. Please try again.",
            "error",
        )

        return _render_lesson_type_form(
            form,
            lesson_type=lesson_type,
            status_code=500,
        )

    if not commit_session(
            success_message="Lesson type updated successfully.",
            debug_message="Failed to commit successfully updated lesson type.",
    ):
        return _render_lesson_type_form(
            form,
            lesson_type=lesson_type,
            status_code=500,
        )

    current_app.logger.info(
        "Lesson type update successful. lesson_type_id=%s, actor_user_id=%s",
        lesson_type.id,
        current_user.id,
    )

    return redirect(
        url_for("admin.lesson_types"),
        code=303,
    )


def _change_lesson_type_status(
    lesson_type_id: int,
    *,
    is_active: bool,
):
    """Activate or deactivate a lesson type."""

    form = LessonTypeStatusForm()

    if not form.validate_on_submit():
        abort(400)

    try:
        set_lesson_type_active(
            lesson_type_id,
            is_active=is_active,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except LessonTypeNotFoundError:
        db.session.rollback()
        abort(404)

    except LessonTypeUnchangedError:
        db.session.rollback()

        flash(
            (
                "The lesson type is already active."
                if is_active
                else "The lesson type is already inactive."
            ),
            "notice",
        )

        return redirect(
            url_for("admin.lesson_types"),
            code=303,
        )

    if commit_session(
            success_message=(
                    "Lesson type activated."
                    if is_active
                    else "Lesson type deactivated."
            ),
            debug_message=(
                    "Failed to commit successful lesson type activation."
                    if is_active
                    else "Failed to commit successful lesson type deactivation."
            ),
    ):
        current_app.logger.info(
            "Lesson type %s successful. lesson_type_id=%s, actor_user_id=%s",
            "activation" if is_active else "deactivation",
            lesson_type_id,
            current_user.id,
        )

    return redirect(
        url_for("admin.lesson_types"),
        code=303,
    )


@admin.post(
    "/lesson-types/<int(min=1):lesson_type_id>/activate",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def activate_lesson_type(lesson_type_id: int):
    return _change_lesson_type_status(
        lesson_type_id,
        is_active=True,
    )


@admin.post(
    "/lesson-types/<int(min=1):lesson_type_id>/deactivate",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def deactivate_lesson_type(lesson_type_id: int):
    return _change_lesson_type_status(
        lesson_type_id,
        is_active=False,
    )


@admin.post(
    "/lesson-types/<int(min=1):lesson_type_id>/delete",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def delete_lesson_type(lesson_type_id: int):
    form = LessonTypeDeleteForm()

    if not form.validate_on_submit():
        abort(400)

    try:
        deleted_lesson_type_id = delete_lesson_type_record(
            lesson_type_id=lesson_type_id,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except LessonTypeNotFoundError:
        db.session.rollback()
        abort(404)

    except LessonTypeActiveError:
        db.session.rollback()

        flash(
            "An active lesson type cannot be deleted.",
            "error",
        )

        return redirect(
            url_for("admin.lesson_types"),
            code=303,
        )

    except LessonTypeRelationshipError:
        db.session.rollback()

        flash(
            "A lesson type associated with existing lessons, packages, "
            "or student-package history cannot be deleted.",
            "error",
        )

        return redirect(
            url_for("admin.lesson_types"),
            code=303,
        )

    except IntegrityError:
        db.session.rollback()

        current_app.logger.exception(
            "Lesson type deletion failed due to an integrity violation.",
        )

        flash(
            "Unable to delete the lesson type. Please try again.",
            "error",
        )

        return redirect(
            url_for("admin.lesson_types"),
            code=303,
        )

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Lesson type deletion failed.",
        )

        flash(
            "Unable to delete the lesson type. Please try again.",
            "error",
        )

        return redirect(
            url_for("admin.lesson_types"),
            code=303,
        )

    if not commit_session(
            success_message="Lesson type deleted successfully.",
            debug_message="Failed to commit successfully deleted lesson type.",
    ):
        return redirect(
            url_for("admin.lesson_types"),
            code=303,
        )

    current_app.logger.info(
        "Lesson type deletion successful. lesson_type_id=%s, actor_user_id=%s",
        deleted_lesson_type_id,
        current_user.id,
    )

    return redirect(
        url_for("admin.lesson_types"),
        code=303,
    )


# ==================================================
# PACKAGE MANAGEMENT
# ==================================================

def _is_package_name_conflict(
    error: IntegrityError,
) -> bool:
    """Check whether an integrity error concerns the unique name."""

    return get_constraint_name(error) == "packages_name_key"


def _render_package_form(
    form: PackageForm,
    *,
    package: Package | None = None,
    status_code: int = 200,
):
    return render_template(
        "admin/packages/form.html",
        form=form,
        package=package,
    ), status_code


@admin.get("/packages")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def packages():
    """Display all packages."""

    return render_template(
        "admin/packages/index.html",
        packages=list_packages(),
        status_form=PackageStatusForm(),
        delete_form=PackageDeleteForm(),
    )


@admin.get("/packages/new")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def new_package():
    """Display the package creation form."""

    return _render_package_form(
        PackageForm(),
    )


@admin.post("/packages/new")
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def create_package():
    """Create a package."""

    form = PackageForm()

    if not form.validate_on_submit():
        return _render_package_form(
            form,
            status_code=400,
        )

    try:
        package = create_package_record(
            lesson_type_id=form.lesson_type_id.data,
            name=form.name.data,
            description=form.description.data,
            display_label=form.display_label.data,
            ideal_for=form.ideal_for.data,
            recommended_pace=form.recommended_pace.data,
            lesson_count=form.lesson_count.data,
            price=form.price.data,
            is_one_time=form.is_one_time.data,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except PackageLessonTypeNotFoundError:
        db.session.rollback()
        abort(404)

    except PackageLessonTypeAvailabilityError:
        db.session.rollback()

        form.lesson_type_id.errors.append(
            "Lesson type unavailable.",
        )

        return _render_package_form(
            form,
            status_code=409,
        )

    except PackageNameConflictError:
        db.session.rollback()

        form.name.errors.append(
            "A package with this name already exists.",
        )

        return _render_package_form(
            form,
            status_code=409,
        )

    except IntegrityError as error:
        is_name_conflict = _is_package_name_conflict(error)

        db.session.rollback()

        if is_name_conflict:
            form.name.errors.append(
                "A package with this name already exists.",
            )

            return _render_package_form(
                form,
                status_code=409,
            )

        current_app.logger.exception(
            "Package creation failed due to an integrity violation.",
        )

        flash(
            "Unable to create the package. Please try again.",
            "error",
        )

        return _render_package_form(
            form,
            status_code=500,
        )

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Package creation failed.",
        )

        flash(
            "Unable to create the package. Please try again.",
            "error",
        )

        return _render_package_form(
            form,
            status_code=500,
        )

    if not commit_session(
            success_message="Package created successfully.",
            debug_message="Failed to commit successfully created package.",
    ):
        return _render_package_form(
            form,
            status_code=500,
        )

    current_app.logger.info(
        "Package creation successful. package_id=%s, actor_user_id=%s",
        package.id,
        current_user.id,
    )

    return redirect(
        url_for("admin.packages"),
        code=303,
    )


@admin.get("/packages/<int(min=1):package_id>/edit")
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
def edit_package(package_id: int):
    """Display the package editing form."""

    package = db.session.get(
        Package,
        package_id,
    )

    if package is None:
        abort(404)

    form = PackageForm(
        obj=package,
        current_package=package,
    )

    return _render_package_form(
        form,
        package=package,
    )


@admin.post("/packages/<int(min=1):package_id>/edit")
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def update_package(package_id: int):
    """Update an existing package."""

    package = db.session.get(
        Package,
        package_id,
    )

    if package is None:
        abort(404)

    form = PackageForm(
        current_package=package,
    )

    if not form.validate_on_submit():
        return _render_package_form(
            form,
            package=package,
            status_code=400,
        )

    try:
        update_package_record(
            package_id,
            lesson_type_id=form.lesson_type_id.data,
            name=form.name.data,
            description=form.description.data,
            display_label=form.display_label.data,
            ideal_for=form.ideal_for.data,
            recommended_pace=form.recommended_pace.data,
            lesson_count=form.lesson_count.data,
            price=form.price.data,
            is_one_time=form.is_one_time.data,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except PackageNotFoundError:
        db.session.rollback()
        abort(404)

    except PackageLessonTypeNotFoundError:
        db.session.rollback()
        abort(404)

    except PackageLessonTypeAvailabilityError:
        db.session.rollback()

        form.lesson_type_id.errors.append(
            "Lesson type unavailable.",
        )

        return _render_package_form(
            form,
            package=package,
            status_code=409,
        )

    except PackageNameConflictError:
        db.session.rollback()

        form.name.errors.append(
            "A package with this name already exists.",
        )

        return _render_package_form(
            form,
            package=package,
            status_code=409,
        )

    except PackageUnchangedError:
        db.session.rollback()

        flash(
            "No changes were made to the package.",
            "notice",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    except PackageConcurrentUpdateError:
        db.session.rollback()

        form.lesson_type_id.errors.append(
            "Lesson type changed unexpectedly. Please try again.",
        )

        return _render_package_form(
            form,
            package=package,
            status_code=409,
        )

    except IntegrityError as error:
        is_name_conflict = _is_package_name_conflict(error)

        db.session.rollback()

        if is_name_conflict:
            form.name.errors.append(
                "A package with this name already exists.",
            )

            return _render_package_form(
                form,
                package=package,
                status_code=409,
            )

        current_app.logger.exception(
            "Package update failed due to an integrity violation.",
        )

        flash(
            "Unable to update the package. Please try again.",
            "error",
        )

        return _render_package_form(
            form,
            package=package,
            status_code=500,
        )

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Package update failed.",
        )

        flash(
            "Unable to update the package. Please try again.",
            "error",
        )

        return _render_package_form(
            form,
            package=package,
            status_code=500,
        )

    if not commit_session(
            success_message="Package updated successfully.",
            debug_message="Failed to commit successfully updated package.",
    ):
        return _render_package_form(
            form,
            package=package,
            status_code=500,
        )

    current_app.logger.info(
        "Package update successful. package_id=%s, actor_user_id=%s",
        package.id,
        current_user.id,
    )

    return redirect(
        url_for("admin.packages"),
        code=303,
    )


def _change_package_status(
    package_id: int,
    *,
    is_active: bool,
):
    """Activate or deactivate a package."""

    form = PackageStatusForm()

    if not form.validate_on_submit():
        abort(400)

    try:
        set_package_active(
            package_id,
            is_active=is_active,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except PackageNotFoundError:
        db.session.rollback()
        abort(404)

    except PackageLessonTypeNotFoundError:
        db.session.rollback()
        abort(404)

    except PackageUnchangedError:
        db.session.rollback()

        flash(
            (
                "The package is already active."
                if is_active
                else "The package is already inactive."
            ),
            "notice",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    except PackageLessonTypeAvailabilityError:
        db.session.rollback()

        flash(
            "This package cannot be activated because its lesson type is inactive.",
            "warning",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    except PackageConcurrentUpdateError:
        db.session.rollback()

        flash(
            "Lesson type changed unexpectedly. Please try again.",
            "warning",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    if commit_session(
            success_message=(
                    "Package activated."
                    if is_active
                    else "Package deactivated."
            ),
            debug_message=(
                    "Failed to commit successful package activation."
                    if is_active
                    else "Failed to commit successful package deactivation."
            ),
    ):
        current_app.logger.info(
            "Package %s successful. package_id=%s, actor_user_id=%s",
            "activation" if is_active else "deactivation",
            package_id,
            current_user.id,
        )

    return redirect(
        url_for("admin.packages"),
        code=303,
    )


@admin.post(
    "/packages/<int(min=1):package_id>/activate",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def activate_package(package_id: int):
    return _change_package_status(
        package_id,
        is_active=True,
    )


@admin.post(
    "/packages/<int(min=1):package_id>/deactivate",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def deactivate_package(package_id: int):
    return _change_package_status(
        package_id,
        is_active=False,
    )


@admin.post(
    "/packages/<int(min=1):package_id>/delete",
)
@user_role_required(
    UserRole.ADMIN,
    fresh=True,
)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
)
def delete_package(package_id: int):
    form = PackageDeleteForm()

    if not form.validate_on_submit():
        abort(400)

    try:
        deleted_package_id = delete_package_record(
            package_id=package_id,
            actor=current_user,
        )

    except (TypeError, ValueError):
        abort(400)

    except PackageNotFoundError:
        db.session.rollback()
        abort(404)

    except PackageLessonTypeNotFoundError:
        db.session.rollback()
        abort(404)

    except PackageConcurrentUpdateError:
        db.session.rollback()

        flash(
            "Lesson type changed unexpectedly. Please try again.",
            "error",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    except PackageActiveError:
        db.session.rollback()

        flash(
            "An active package cannot be deleted.",
            "error",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    except PackageRelationshipError:
        db.session.rollback()

        flash(
            "A package with existing student-package history cannot be deleted.",
            "error",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    except IntegrityError:
        db.session.rollback()

        current_app.logger.exception(
            "Package deletion failed due to an integrity violation.",
        )

        flash(
            "Unable to delete the package. Please try again.",
            "error",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Package deletion failed.",
        )

        flash(
            "Unable to delete the package. Please try again.",
            "error",
        )

        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    if not commit_session(
            success_message="Package deleted successfully.",
            debug_message="Failed to commit successfully deleted package.",
    ):
        return redirect(
            url_for("admin.packages"),
            code=303,
        )

    current_app.logger.info(
        "Package deletion successful. package_id=%s, actor_user_id=%s",
        deleted_package_id,
        current_user.id,
    )

    return redirect(
        url_for("admin.packages"),
        code=303,
    )
