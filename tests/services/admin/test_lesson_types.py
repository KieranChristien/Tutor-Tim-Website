import pytest
from sqlalchemy import select

from tests.support.users import make_verified_user

from web import db
from web.models.audit_log import AuditLog
from web.models.lesson import LessonType
from web.models.user import User, UserRole
from web.services.admin.lesson_types import (
    LessonTypeNameConflictError,
    LessonTypeNotFoundError,
    LessonTypeUnchangedError,
    create_lesson_type,
    list_lesson_types,
    set_lesson_type_active,
    update_lesson_type,
    delete_lesson_type,
    LessonTypeActiveError,
    LessonTypeRelationshipError,
)


def _get_audit_event(
    action: str,
    lesson_type: LessonType,
) -> AuditLog | None:
    """Return the audit event for a lesson type action."""

    return db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == action,
            AuditLog.entity_type == "lesson_type",
            AuditLog.entity_id == str(lesson_type.id),
        ),
    )


# ==================================================
# LISTING
# ==================================================


def test_list_lesson_types_returns_alphabetically(
    lesson_type_factory,
):
    lesson_type_factory(name="Writing")
    lesson_type_factory(name="Conversation")
    lesson_type_factory(
        name="Grammar",
        is_active=False,
    )

    items = list_lesson_types()

    assert [
               item.lesson_type.name
               for item in items
           ] == [
               "Conversation",
               "Grammar",
               "Writing",
           ]

    assert all(
        item.has_relationships is False
            for item in items
    )


def test_list_lesson_types_identifies_existing_relationships(
    lesson_type_factory,
    package_factory,
    lesson_factory,
):
    unused_type = lesson_type_factory(
        name="Unused",
        is_active=False,
    )

    type_with_package = lesson_type_factory(
        name="Package relationship",
        is_active=False,
    )

    type_with_lesson = lesson_type_factory(
        name="Lesson relationship",
        is_active=False,
    )

    package_factory(
        lesson_type=type_with_package,
    )

    lesson_factory(
        lesson_type=type_with_lesson,
    )

    items = list_lesson_types()

    items_by_id = {
        item.lesson_type.id: item
        for item in items
    }

    assert (
            items_by_id[unused_type.id].has_relationships
            is False
    )

    assert (
            items_by_id[type_with_package.id].has_relationships
            is True
    )

    assert (
            items_by_id[type_with_lesson.id].has_relationships
            is True
    )


# ==================================================
# CREATION
# ==================================================


def test_create_lesson_type_normalises_values_and_records_audit(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    lesson_type = create_lesson_type(
        name="  Conversation  ",
        description="  General speaking practice.  ",
        duration_minutes=45,
        slot_interval_minutes=60,
        actor=admin,
    )

    assert lesson_type.id is not None
    assert lesson_type.name == "Conversation"
    assert lesson_type.description == "General speaking practice."
    assert lesson_type.duration_minutes == 45
    assert lesson_type.slot_interval_minutes == 60
    assert lesson_type.is_active is True

    audit = _get_audit_event(
        "lesson_type.created",
        lesson_type,
    )

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert bool(audit.old_values is None)
    assert audit.new_values == {
        "name": "Conversation",
        "description": "General speaking practice.",
        "duration_minutes": 45,
        "slot_interval_minutes": 60,
        "is_active": True,
    }


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  Speaking practice.  ", "Speaking practice."),
    ],
)
def test_create_lesson_type_normalises_optional_description(
    user_factory,
    description,
    expected,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    lesson_type = create_lesson_type(
        name="Conversation",
        description=description,
        duration_minutes=45,
        slot_interval_minutes=60,
        actor=admin,
    )

    assert lesson_type.description == expected


def test_create_lesson_type_rejects_duplicate_name(
    user_factory,
    lesson_type_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    lesson_type_factory(name="Conversation")

    with pytest.raises(LessonTypeNameConflictError):
        create_lesson_type(
            name="Conversation",
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=admin,
        )


def test_create_lesson_type_rejects_non_admin(
    user_factory,
):
    student = make_verified_user(user_factory)

    with pytest.raises(PermissionError):
        create_lesson_type(
            name="Conversation",
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=student,
        )


def test_create_lesson_type_rejects_missing_actor():
    with pytest.raises(PermissionError):
        create_lesson_type(
            name="Conversation",
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=None,
        )


def test_create_lesson_type_requires_persisted_admin():
    admin = User(role=UserRole.ADMIN)

    with pytest.raises(
            ValueError,
            match="persisted administrator",
    ):
        create_lesson_type(
            name="Conversation",
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=admin,
        )


@pytest.mark.parametrize(
    "name",
    [
        "",
        "   ",
        None,
        123,
        "x" * 251,
    ],
)
def test_create_lesson_type_rejects_invalid_name(
    user_factory,
    name,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    with pytest.raises(ValueError):
        create_lesson_type(
            name=name,
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=admin,
        )


@pytest.mark.parametrize(
    "description",
    [
        123,
        False,
        [],
    ],
)
def test_create_lesson_type_rejects_invalid_description(
    user_factory,
    description,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    with pytest.raises(ValueError):
        create_lesson_type(
            name="Conversation",
            description=description,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=admin,
        )


@pytest.mark.parametrize(
    ("duration_minutes", "slot_interval_minutes"),
    [
        (0, 60),
        (-1, 60),
        (True, 60),
        ("60", 60),
        (60, 0),
        (60, -1),
        (60, False),
        (60, "60"),
        (61, 60),
    ],
)
def test_create_lesson_type_rejects_invalid_durations(
    user_factory,
    duration_minutes,
    slot_interval_minutes,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    with pytest.raises(ValueError):
        create_lesson_type(
            name="Conversation",
            description=None,
            duration_minutes=duration_minutes,
            slot_interval_minutes=slot_interval_minutes,
            actor=admin,
        )


# ==================================================
# UPDATING
# ==================================================


def test_update_lesson_type_updates_values_and_records_audit(
    user_factory,
    lesson_type_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    lesson_type = lesson_type_factory(
        name="Conversation",
        duration_minutes=60,
        slot_interval_minutes=60,
    )

    updated = update_lesson_type(
        lesson_type.id,
        name="  Intensive conversation  ",
        description="  Advanced speaking practice.  ",
        duration_minutes=45,
        slot_interval_minutes=60,
        actor=admin,
    )

    assert updated.name == "Intensive conversation"
    assert updated.description == "Advanced speaking practice."
    assert updated.duration_minutes == 45
    assert updated.slot_interval_minutes == 60

    audit = _get_audit_event(
        "lesson_type.updated",
        lesson_type,
    )

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert audit.old_values == {
        "name": "Conversation",
        "description": None,
        "duration_minutes": 60,
        "slot_interval_minutes": 60,
    }
    assert audit.new_values == {
        "name": "Intensive conversation",
        "description": "Advanced speaking practice.",
        "duration_minutes": 45,
        "slot_interval_minutes": 60,
    }


def test_update_lesson_type_rejects_unchanged_values(
    user_factory,
    lesson_type_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    lesson_type = lesson_type_factory(
        name="Conversation",
        duration_minutes=60,
        slot_interval_minutes=60,
    )

    with pytest.raises(LessonTypeUnchangedError):
        update_lesson_type(
            lesson_type.id,
            name="  Conversation  ",
            description=None,
            duration_minutes=60,
            slot_interval_minutes=60,
            actor=admin,
        )


def test_update_lesson_type_rejects_duplicate_name(
    user_factory,
    lesson_type_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    lesson_type = lesson_type_factory(
        name="Conversation",
    )
    lesson_type_factory(
        name="Grammar",
    )

    with pytest.raises(LessonTypeNameConflictError):
        update_lesson_type(
            lesson_type.id,
            name="Grammar",
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=admin,
        )

    assert lesson_type.name == "Conversation"


def test_update_lesson_type_rejects_missing_lesson_type(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    with pytest.raises(LessonTypeNotFoundError):
        update_lesson_type(
            999999,
            name="Conversation",
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=admin,
        )


@pytest.mark.parametrize(
    "lesson_type_id",
    [
        0,
        -1,
        True,
        1.5,
        "1",
        None,
    ],
)
def test_update_lesson_type_rejects_invalid_id(
    user_factory,
    lesson_type_id,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    with pytest.raises(ValueError):
        update_lesson_type(
            lesson_type_id,
            name="Conversation",
            description=None,
            duration_minutes=45,
            slot_interval_minutes=60,
            actor=admin,
        )


# ==================================================
# ACTIVATION AND DEACTIVATION
# ==================================================


@pytest.mark.parametrize(
    ("old_status", "new_status", "action"),
    [
        (True, False, "lesson_type.deactivated"),
        (False, True, "lesson_type.activated"),
    ],
)
def test_set_lesson_type_active_updates_status_and_records_audit(
    user_factory,
    lesson_type_factory,
    old_status,
    new_status,
    action,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    lesson_type = lesson_type_factory(
        name="Conversation",
        is_active=old_status,
    )

    updated = set_lesson_type_active(
        lesson_type.id,
        is_active=new_status,
        actor=admin,
    )

    assert bool(updated.is_active is new_status)

    audit = _get_audit_event(
        action,
        lesson_type,
    )

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert audit.old_values == {
        "is_active": old_status,
    }
    assert audit.new_values == {
        "is_active": new_status,
    }


def test_set_lesson_type_active_rejects_unchanged_status(
    user_factory,
    lesson_type_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    lesson_type = lesson_type_factory(
        is_active=True,
    )

    with pytest.raises(LessonTypeUnchangedError):
        set_lesson_type_active(
            lesson_type.id,
            is_active=True,
            actor=admin,
        )


@pytest.mark.parametrize(
    "is_active",
    [
        1,
        0,
        "true",
        None,
    ],
)
def test_set_lesson_type_active_rejects_non_boolean_status(
    user_factory,
    lesson_type_factory,
    is_active,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    lesson_type = lesson_type_factory()

    with pytest.raises(ValueError):
        set_lesson_type_active(
            lesson_type.id,
            is_active=is_active,
            actor=admin,
        )


# ==================================================
# DELETION
# ==================================================


def test_delete_lesson_type_deletes_unused_inactive_type(
    user_factory,
    lesson_type_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    lesson_type = lesson_type_factory(
        is_active=False,
    )

    lesson_type_id = lesson_type.id

    deleted_id = delete_lesson_type(
        lesson_type_id,
        actor=admin,
    )

    assert deleted_id == lesson_type_id

    assert db.session.get(
        LessonType,
        lesson_type_id,
    ) is None

    assert _get_audit_event(
        "lesson_type.deleted",
        lesson_type,
    ) is not None


def test_delete_lesson_type_rejects_active_type(
    user_factory,
    lesson_type_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    lesson_type = lesson_type_factory(
        is_active=True,
    )

    with pytest.raises(LessonTypeActiveError):
        delete_lesson_type(
            lesson_type.id,
            actor=admin,
        )

    assert db.session.get(
        LessonType,
        lesson_type.id,
    ) is not None


def test_delete_lesson_type_rejects_existing_packages(
    user_factory,
    lesson_type_factory,
    package_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    lesson_type = lesson_type_factory(
        is_active=False,
    )

    package_factory(
        lesson_type=lesson_type,
        is_active=True,
    )

    with pytest.raises(LessonTypeRelationshipError):
        delete_lesson_type(
            lesson_type.id,
            actor=admin,
        )

    assert db.session.get(
        LessonType,
        lesson_type.id,
    ) is not None


def test_delete_lesson_type_rejects_existing_lessons(
    user_factory,
    lesson_type_factory,
    lesson_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    lesson_type = lesson_type_factory(
        is_active=False,
    )

    lesson_factory(
        lesson_type=lesson_type,
    )

    with pytest.raises(LessonTypeRelationshipError):
        delete_lesson_type(
            lesson_type.id,
            actor=admin,
        )

    assert db.session.get(
        LessonType,
        lesson_type.id,
    ) is not None


# ==================================================
# TRANSACTION OWNERSHIP
# ==================================================


def test_create_lesson_type_does_not_commit_caller_transaction(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    lesson_type = create_lesson_type(
        name="Conversation",
        description=None,
        duration_minutes=45,
        slot_interval_minutes=60,
        actor=admin,
    )
    lesson_type_id = lesson_type.id

    # The service may flush, but the caller controls the transaction.
    db.session.rollback()

    assert db.session.get(LessonType, lesson_type_id) is None

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.created",
            AuditLog.entity_id == str(lesson_type_id),
        ),
    ) is None
