from dataclasses import dataclass

from sqlalchemy import select, or_

from web import db

from web.models.lesson import LessonType
from web.models.user import User
from web.services.admin.common import _validate_admin

from web.services.audit import record_user_audit_event


@dataclass(frozen=True, slots=True)
class LessonTypeListItem:
    """Lesson-type data required by the administrator listing."""

    lesson_type: LessonType
    has_relationships: bool


class LessonTypeError(Exception):
    """Base exception for lesson type administration."""


class LessonTypeActiveError(LessonTypeError):
    """The lesson type must be inactive."""


class LessonTypeNameConflictError(LessonTypeError):
    """Another lesson type already uses the requested name."""


class LessonTypeNotFoundError(LessonTypeError):
    """The requested lesson type does not exist."""


class LessonTypeRelationshipError(LessonTypeError):
    """The lesson type has existing relationships."""


class LessonTypeUnchangedError(LessonTypeError):
    """The requested change would not change the lesson type."""


def _validate_name(name: str) -> str:
    """Validate and normalise a lesson type name."""

    if not isinstance(name, str):
        raise ValueError("The lesson type name must be a string.")

    name = name.strip()

    if not name:
        raise ValueError("A lesson type name is required.")

    if len(name) > 250:
        raise ValueError(
            "The lesson type name must be 250 characters or fewer.",
        )

    return name


def _validate_description(description: str | None) -> str | None:
    """Normalise an optional lesson type description."""

    if description is None:
        return None

    if not isinstance(description, str):
        raise ValueError(
            "The lesson type description must be a string.",
        )

    description = description.strip()

    if len(description) > 2000:
        raise ValueError(
            "The lesson type description must be 2000 characters or fewer.",
        )

    return description or None


def _validate_durations(
    duration_minutes: int,
    slot_interval_minutes: int,
) -> None:
    """Validate lesson duration and slot interval."""

    for value, field_name in (
            (duration_minutes, "duration_minutes"),
            (slot_interval_minutes, "slot_interval_minutes"),
    ):
        if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
        ):
            raise ValueError(
                f"{field_name} must be a positive integer.",
            )

    if duration_minutes > slot_interval_minutes:
        raise ValueError(
            "Lesson duration cannot exceed the slot interval.",
        )


def _validate_lesson_type_id(lesson_type_id: int) -> None:
    """Validate lesson type id."""

    if (
            not isinstance(lesson_type_id, int)
            or isinstance(lesson_type_id, bool)
            or lesson_type_id <= 0
    ):
        raise ValueError(
            "lesson_type_id must be a positive integer.",
        )


def _get_lesson_type(
    lesson_type_id: int,
    *,
    lock: bool = False,
) -> LessonType:
    """Retrieve a lesson type, optionally locking its database row."""

    _validate_lesson_type_id(lesson_type_id)

    query = select(LessonType).where(
        LessonType.id == lesson_type_id,
    )

    if lock:
        query = query.with_for_update().execution_options(
            populate_existing=True,
        )

    lesson_type = db.session.scalar(query)

    if lesson_type is None:
        raise LessonTypeNotFoundError(
            "The requested lesson type could not be found.",
        )

    return lesson_type


def _validate_unique_name(
    name: str,
    *,
    exclude_id: int | None = None,
) -> None:
    """Check whether another lesson type already uses this name."""

    query = select(LessonType.id).where(
        LessonType.name == name,
    )

    if exclude_id is not None:
        query = query.where(
            LessonType.id != exclude_id,
        )

    if db.session.scalar(query) is not None:
        raise LessonTypeNameConflictError(
            "A lesson type with this name already exists.",
        )


def list_lesson_types() -> list[LessonTypeListItem]:
    """Return lesson types and their relationship-existence flags."""

    has_relationships = or_(
        LessonType.lessons.any(),
        LessonType.packages.any(),
        LessonType.student_packages.any(),
    ).label("has_relationships")

    statement = (
        select(
            LessonType,
            has_relationships,
        )
        .order_by(
            LessonType.name.asc(),
            LessonType.id.asc(),
        )
    )

    rows = db.session.execute(statement).all()

    return [
        LessonTypeListItem(
            lesson_type=lesson_type,
            has_relationships=bool(has_relationships),
        )
        for lesson_type, has_relationships in rows
    ]


def create_lesson_type(
    *,
    name: str,
    description: str | None,
    duration_minutes: int,
    slot_interval_minutes: int,
    actor: User,
) -> LessonType:
    """
    Create a lesson type and record the administrator action.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)

    name = _validate_name(name)
    description = _validate_description(description)

    _validate_durations(
        duration_minutes,
        slot_interval_minutes,
    )

    _validate_unique_name(name)

    lesson_type = LessonType(
        name=name,
        description=description,
        duration_minutes=duration_minutes,
        slot_interval_minutes=slot_interval_minutes,
        is_active=True,
    )

    db.session.add(lesson_type)

    # The audit event needs the generated lesson type ID.
    # This flush does not commit the transaction.
    db.session.flush()

    record_user_audit_event(
        actor=actor,
        action="lesson_type.created",
        entity_type="lesson_type",
        entity_id=lesson_type.id,
        new_values={
            "name": lesson_type.name,
            "description": lesson_type.description,
            "duration_minutes": lesson_type.duration_minutes,
            "slot_interval_minutes": lesson_type.slot_interval_minutes,
            "is_active": lesson_type.is_active,
        },
    )

    return lesson_type


def update_lesson_type(
    lesson_type_id: int,
    *,
    name: str,
    description: str | None,
    duration_minutes: int,
    slot_interval_minutes: int,
    actor: User,
) -> LessonType:
    """
    Update a lesson type and record the administrator action.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)

    _validate_lesson_type_id(lesson_type_id)

    name = _validate_name(name)
    description = _validate_description(description)

    _validate_durations(
        duration_minutes,
        slot_interval_minutes,
    )

    lesson_type = _get_lesson_type(
        lesson_type_id,
        lock=True,
    )

    _validate_unique_name(
        name,
        exclude_id=lesson_type.id,
    )

    old_values = {
        "name": lesson_type.name,
        "description": lesson_type.description,
        "duration_minutes": lesson_type.duration_minutes,
        "slot_interval_minutes": lesson_type.slot_interval_minutes,
    }

    new_values = {
        "name": name,
        "description": description,
        "duration_minutes": duration_minutes,
        "slot_interval_minutes": slot_interval_minutes,
    }

    if old_values == new_values:
        raise LessonTypeUnchangedError(
            "The lesson type has not been changed.",
        )

    lesson_type.name = name
    lesson_type.description = description
    lesson_type.duration_minutes = duration_minutes
    lesson_type.slot_interval_minutes = slot_interval_minutes

    record_user_audit_event(
        actor=actor,
        action="lesson_type.updated",
        entity_type="lesson_type",
        entity_id=lesson_type.id,
        old_values=old_values,
        new_values=new_values,
    )

    db.session.flush()

    return lesson_type


def set_lesson_type_active(
    lesson_type_id: int,
    *,
    is_active: bool,
    actor: User,
) -> LessonType:
    """
    Activate or deactivate a lesson type.

    Existing lessons and packages are preserved.
    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)

    _validate_lesson_type_id(lesson_type_id)

    if not isinstance(is_active, bool):
        raise ValueError("is_active must be a boolean.")

    lesson_type = _get_lesson_type(
        lesson_type_id,
        lock=True,
    )

    if lesson_type.is_active == is_active:
        raise LessonTypeUnchangedError(
            "The lesson type already has the requested status.",
        )

    old_status = lesson_type.is_active
    lesson_type.is_active = is_active

    record_user_audit_event(
        actor=actor,
        action=(
            "lesson_type.activated"
            if is_active
            else "lesson_type.deactivated"
        ),
        entity_type="lesson_type",
        entity_id=lesson_type.id,
        old_values={
            "is_active": old_status,
        },
        new_values={
            "is_active": is_active,
        },
    )

    db.session.flush()

    return lesson_type


def delete_lesson_type(
    lesson_type_id: int,
    *,
    actor: User,
) -> int:
    """
    Delete an unused, inactive lesson type.

    Lesson types with existing lessons, packages, or student packages
    cannot be deleted.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)
    _validate_lesson_type_id(lesson_type_id)

    lesson_type = _get_lesson_type(
        lesson_type_id,
        lock=True,
    )

    # Deletion requires an inactive lesson type.
    if lesson_type.is_active:
        raise LessonTypeActiveError(
            "An active lesson type cannot be deleted.",
        )

    has_relationships = (
        db.session.scalar(
            select(LessonType.id).where(
                LessonType.id == lesson_type.id,
                or_(
                    LessonType.lessons.any(),
                    LessonType.packages.any(),
                    LessonType.student_packages.any(),
                ),
            ),
        ) is not None
    )

    if has_relationships:
        raise LessonTypeRelationshipError(
            "A lesson type with existing relationships cannot be deleted.",
        )

    old_values = {
        "name": lesson_type.name,
        "description": lesson_type.description,
        "duration_minutes": lesson_type.duration_minutes,
        "slot_interval_minutes": lesson_type.slot_interval_minutes,
        "is_active": lesson_type.is_active,
    }

    record_user_audit_event(
        actor=actor,
        action="lesson_type.deleted",
        entity_type="lesson_type",
        entity_id=lesson_type.id,
        old_values=old_values,
    )

    db.session.delete(lesson_type)
    db.session.flush()

    return lesson_type_id
