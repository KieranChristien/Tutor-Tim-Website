from sqlalchemy import func, select, update, or_

from web import db

from web.models.auth import AuthToken
from web.models.user import User, UserRole
from web.services.admin.common import _validate_admin

from web.services.audit import record_user_audit_event

STUDENT_PAGE_SIZE = 20


class StudentStatusError(Exception):
    """Base exception for administrator student-status operations."""


class StudentNotFoundError(StudentStatusError):
    """The requested student does not exist or is unavailable."""


class StudentStatusUnchangedError(StudentStatusError):
    """The student already has the requested status."""


def _validate_student_id(student_id: int) -> None:
    """Validate a student ID."""

    if (
            not isinstance(student_id, int)
            or isinstance(student_id, bool)
            or student_id <= 0
    ):
        raise ValueError(
            "student_id must be a positive integer.",
        )


def _validate_requested_page(requested_page: int) -> None:
    """Validate a requested pagination page."""

    if (
            not isinstance(requested_page, int)
            or isinstance(requested_page, bool)
            or requested_page < 1
    ):
        raise ValueError(
            "Page number must be a positive integer.",
        )


def _validate_query(query: str) -> str:
    """Validate and normalise the student search query."""

    if not isinstance(query, str):
        raise ValueError(
            "The student search query must be a string.",
        )

    return query.strip()


def _validate_status(status: str) -> None:
    """Validate the requested student account-status filter."""

    if (
            not isinstance(status, str)
            or status not in {"all", "active", "inactive"}
    ):
        raise ValueError(
            "The student status filter is invalid.",
        )


def _validate_reason(reason: str) -> str:
    """Validate and normalise an administrator's status-change reason."""

    if not isinstance(reason, str):
        raise ValueError(
            "A valid reason is required.",
        )

    reason = reason.strip()

    if not reason or len(reason) > 500:
        raise ValueError(
            "The reason must contain between 1 and 500 characters.",
        )

    return reason


def _get_student(
    student_id: int,
    *,
    lock: bool = False,
) -> User:
    """Retrieve a student, optionally locking their database row."""

    _validate_student_id(student_id)

    query = select(User).where(
        User.id == student_id,
        User.role == UserRole.STUDENT,
        User.deleted_at.is_(None),
        User.anonymized_at.is_(None),
    )

    if lock:
        query = query.with_for_update().execution_options(
            populate_existing=True,
        )

    student = db.session.scalar(query)

    if student is None:
        raise StudentNotFoundError(
            "The requested student could not be found.",
        )

    return student


def query_students(
    requested_page: int,
    query: str,
    status: str,
) -> tuple[list[User], dict[str, int]]:
    """Return students and pagination according to query parameters."""

    _validate_requested_page(requested_page)

    query = _validate_query(query)
    _validate_status(status)

    filters = [
        User.role == UserRole.STUDENT,
        User.deleted_at.is_(None),
        User.anonymized_at.is_(None),
    ]

    # Filter by account status.
    if status == "active":
        filters.append(
            User.is_active.is_(True),
        )

    elif status == "inactive":
        filters.append(
            User.is_active.is_(False),
        )

    # Search names and contact details.
    if query:
        search_pattern = f"%{query}%"

        filters.append(
            or_(
                User.name.ilike(search_pattern),
                User.email.ilike(search_pattern),
                User.phone_number.ilike(search_pattern),
            ),
        )

    # Calculate the total number of matching students.
    total = (
        db.session.scalar(
            select(func.count())
            .select_from(User)
            .where(*filters),
        ) or 0
    )

    pages = max(
        1,
        (total + STUDENT_PAGE_SIZE - 1) // STUDENT_PAGE_SIZE,
    )

    # Avoid displaying an empty page when a user requests
    # a page number beyond the available results.
    page = min(requested_page, pages)

    students_query = (
        select(User)
        .where(*filters)
        .order_by(
            func.lower(User.name).asc(),
            User.id.asc(),
        )
        .limit(STUDENT_PAGE_SIZE)
        .offset(
            (page - 1) * STUDENT_PAGE_SIZE,
        )
    )

    return (
        db.session.scalars(students_query).all(),
        {
            "page": page,
            "pages": pages,
            "total": total,
            "per_page": STUDENT_PAGE_SIZE,
        },
    )


def set_student_active(
    student_id: int,
    *,
    is_active: bool,
    actor: User,
    reason: str,
) -> User:
    """Activate or deactivate a student account.

    Existing sessions are invalidated.
    Outstanding authentication tokens are revoked.
    The administrator's action is audited.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)
    _validate_student_id(student_id)

    if not isinstance(is_active, bool):
        raise ValueError("is_active must be a boolean.")

    reason = _validate_reason(reason)

    # Lock the student row to prevent concurrent status changes.
    student = _get_student(
        student_id,
        lock=True,
    )

    if student.is_active == is_active:
        raise StudentStatusUnchangedError(
            "The student already has the requested account status.",
        )

    previous_status = student.is_active
    previous_session_version = student.session_version

    # Update the account.
    student.is_active = is_active

    # Invalidate existing sessions on every device.
    student.session_version += 1

    # Revoke all outstanding authentication tokens.
    db.session.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == student.id,
            AuthToken.used_at.is_(None),
            AuthToken.revoked_at.is_(None),
        )
        .values(
            revoked_at=func.greatest(
                func.now(),
                AuthToken.created_at,
            ),
        )
        .execution_options(
            synchronize_session=False,
        ),
    )

    # Record the administrator's action.
    action = (
        "student.activated"
        if is_active
        else "student.deactivated"
    )

    record_user_audit_event(
        actor=actor,
        action=action,
        entity_type="user",
        entity_id=student.id,
        old_values={
            "is_active": previous_status,
            "session_version": previous_session_version,
        },
        new_values={
            "is_active": is_active,
            "session_version": student.session_version,
        },
        metadata={
            "reason": reason,
        },
    )

    db.session.flush()

    return student
