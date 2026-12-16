from sqlalchemy import func, select, update

from web import db

from web.models.auth import AuthToken
from web.models.user import User, UserRole

from web.services.audit import record_user_audit_event
from web.services.database import flush_session


class StudentStatusError(Exception):
    """Base exception for administrator student-status operations."""


class StudentNotFoundError(StudentStatusError):
    """The requested student does not exist or is unavailable."""


class StudentStatusUnchangedError(StudentStatusError):
    """The student already has the requested status."""


def set_student_active(
    student_id: int,
    *,
    is_active: bool,
    actor: User,
    reason: str,
) -> User:
    """
    Activate or deactivate a student account.

    Behaviour:
      - Only an administrator can perform the operation.
      - Only existing, non-deleted student accounts are eligible.
      - Existing sessions are invalidated.
      - Outstanding authentication tokens are revoked.
      - The administrator's action is audited.

    The caller owns the transaction.
    This function never commits.
    """

    if (
            not isinstance(student_id, int)
            or isinstance(student_id, bool)
            or student_id <= 0
    ):
        raise ValueError("student_id must be a positive integer.")

    if not isinstance(is_active, bool):
        raise ValueError("is_active must be a boolean.")

    if actor is None or actor.role != UserRole.ADMIN:
        raise PermissionError(
            "Only administrators can change student account status.",
        )

    if not isinstance(reason, str):
        raise ValueError("A valid reason is required.")

    reason = reason.strip()

    if not reason or len(reason) > 500:
        raise ValueError(
            "The reason must contain between 1 and 500 characters.",
        )

    # Lock the student row to prevent concurrent status changes.
    student = db.session.scalar(
        select(User)
        .where(
            User.id == student_id,
            User.role == UserRole.STUDENT,
            User.deleted_at.is_(None),
            User.anonymized_at.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if student is None:
        raise StudentNotFoundError(
            "The requested student could not be found.",
        )

    if student.is_active == is_active:
        raise StudentStatusUnchangedError(
            "The student already has the requested account status.",
        )

    previous_status = student.is_active
    previous_session_version = student.session_version

    # Update the account.
    student.is_active = is_active

    # Invalidate sessions on every device.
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
            revoked_at=func.now(),
        )
        .execution_options(synchronize_session=False),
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

    if not flush_session(
            error_message=None,
            debug_message="Failed to update student account status.",
            rollback_on_error=False,
    ):
        raise StudentStatusError(
            "Unable to update the student's account status.",
        )

    return student
