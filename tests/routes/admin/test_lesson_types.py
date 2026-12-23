import re
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from tests.support.authentication import login_as
from tests.support.users import make_verified_user

from web import db
from web.models.audit_log import AuditLog
from web.models.lesson import LessonType
from web.models.user import UserRole


# ==================================================
# HELPERS
# ==================================================


def _get_lesson_type_audit(
    action: str,
    lesson_type: LessonType,
) -> AuditLog | None:
    """Retrieve an audit event for a lesson type."""

    return db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == action,
            AuditLog.entity_type == "lesson_type",
            AuditLog.entity_id == str(lesson_type.id),
        ),
    )


def _make_admin(user_factory):
    """Create a verified administrator account."""

    return make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )


def _make_integrity_error(
    constraint_name: str,
) -> IntegrityError:
    """
    Create an IntegrityError containing PostgreSQL-style
    constraint information.
    """

    original_error = Exception(
        "Simulated database integrity violation.",
    )

    original_error.diag = SimpleNamespace(
        constraint_name=constraint_name,
    )

    return IntegrityError(
        statement="INSERT INTO lesson_types (...) VALUES (...)",
        params={},
        orig=original_error,
    )


# ==================================================
# ACCESS CONTROL
# ==================================================


def test_anonymous_user_cannot_access_lesson_type_directory(client):
    response = client.get("/admin/lesson-types")

    assert response.status_code == 302
    assert response.headers["Location"].startswith(
        "/_test/login-required",
    )


def test_student_cannot_access_lesson_type_directory(
    client,
    user_factory,
):
    student = make_verified_user(user_factory)
    login_as(client, student)

    response = client.get("/admin/lesson-types")

    assert response.status_code == 403


def test_student_cannot_create_lesson_type(
    client,
    user_factory,
):
    student = make_verified_user(user_factory)
    login_as(client, student)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Conversation",
            "duration_minutes": 60,
            "slot_interval_minutes": 60,
        },
    )

    assert response.status_code == 403

    assert db.session.scalar(
        select(LessonType.id).where(
            LessonType.name == "Conversation",
        ),
    ) is None


def test_student_cannot_edit_lesson_type(
    client,
    user_factory,
    lesson_type_factory,
):
    student = make_verified_user(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
    )
    login_as(client, student)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Updated conversation",
            "duration_minutes": 60,
            "slot_interval_minutes": 60,
        },
    )

    assert response.status_code == 403

    db.session.refresh(lesson_type)

    assert lesson_type.name == "Conversation"


def test_student_cannot_change_lesson_type_status(
    client,
    user_factory,
    lesson_type_factory,
):
    student = make_verified_user(user_factory)
    lesson_type = lesson_type_factory(
        is_active=True,
    )
    login_as(client, student)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/deactivate",
    )

    assert response.status_code == 403

    db.session.refresh(lesson_type)

    assert lesson_type.is_active is True


# ==================================================
# DIRECTORY
# ==================================================


def test_admin_can_view_lesson_type_directory(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)

    lesson_type_factory(
        name="Conversation",
    )
    lesson_type_factory(
        name="Grammar",
        is_active=False,
    )

    login_as(client, admin)

    response = client.get("/admin/lesson-types")

    assert response.status_code == 200
    assert b"Conversation" in response.data
    assert b"Grammar" in response.data
    assert b"Active" in response.data
    assert b"Inactive" in response.data


def test_lesson_type_directory_displays_empty_state(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.get("/admin/lesson-types")

    assert response.status_code == 200
    assert b"No lesson types yet" in response.data


# ==================================================
# CREATE FORM
# ==================================================


def test_admin_can_view_new_lesson_type_form(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.get("/admin/lesson-types/new")

    assert response.status_code == 200
    assert b"New lesson type" in response.data
    assert b"Lesson type name" in response.data
    assert b"Lesson duration" in response.data
    assert b"Booking slot interval" in response.data


# ==================================================
# CREATE LESSON TYPE
# ==================================================


def test_admin_can_create_lesson_type(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "  Conversation  ",
            "description": "  General speaking practice.  ",
            "duration_minutes": "45",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 303
    assert response.headers["Location"].endswith(
        "/admin/lesson-types",
    )

    lesson_type = db.session.scalar(
        select(LessonType).where(
            LessonType.name == "Conversation",
        ),
    )

    assert lesson_type is not None
    assert lesson_type.description == "General speaking practice."
    assert lesson_type.duration_minutes == 45
    assert lesson_type.slot_interval_minutes == 60
    assert lesson_type.is_active is True

    audit = _get_lesson_type_audit(
        "lesson_type.created",
        lesson_type,
    )

    assert audit is not None
    assert audit.actor_user_id == admin.id


def test_create_lesson_type_allows_empty_description(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Grammar",
            "description": "   ",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 303

    lesson_type = db.session.scalar(
        select(LessonType).where(
            LessonType.name == "Grammar",
        ),
    )

    assert lesson_type is not None
    assert lesson_type.description is None


def test_create_lesson_type_rejects_blank_name(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "   ",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 400
    assert b"Please enter a lesson type name." in response.data

    assert db.session.scalar(
        select(LessonType.id),
    ) is None


def test_create_lesson_type_rejects_name_longer_than_250_characters(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "x" * 251,
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 400

    assert db.session.scalar(
        select(LessonType.id),
    ) is None


def test_create_lesson_type_rejects_duration_longer_than_interval(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "30",
        },
    )

    assert response.status_code == 400
    assert b"Lesson duration cannot exceed the slot interval." in response.data

    assert db.session.scalar(
        select(LessonType.id),
    ) is None


@pytest.mark.parametrize(
    ("duration", "interval"),
    [
        ("0", "60"),
        ("-1", "60"),
        ("60", "0"),
        ("60", "-1"),
        ("invalid", "60"),
        ("60", "invalid"),
    ],
)
def test_create_lesson_type_rejects_invalid_numeric_values(
    client,
    user_factory,
    duration,
    interval,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": duration,
            "slot_interval_minutes": interval,
        },
    )

    assert response.status_code == 400

    assert db.session.scalar(
        select(LessonType.id),
    ) is None


def test_create_lesson_type_rejects_duplicate_name(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)

    lesson_type_factory(
        name="Conversation",
    )

    db.session.commit()

    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 409
    assert b"already exists" in response.data

    assert db.session.scalar(
        select(LessonType.id).where(
            LessonType.name == "Conversation",
        ),
    ) is not None

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.created",
        ),
    ) is None


def test_create_lesson_type_handles_database_name_conflict(
    client,
    user_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    def fail_create(**kwargs):
        # Simulate a database write that succeeds initially.
        db.session.add(
            LessonType(
                name=kwargs["name"],
                duration_minutes=kwargs["duration_minutes"],
                slot_interval_minutes=kwargs["slot_interval_minutes"],
            ),
        )
        db.session.flush()

        # Simulate a unique-name constraint violation.
        raise _make_integrity_error(
            "lesson_types_name_key",
        )

    monkeypatch.setattr(
        "web.routes.admin.create_lesson_type_record",
        fail_create,
    )

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 409

    assert b"already exists" in response.data

    # The flushed database change must have been rolled back.
    assert db.session.scalar(
        select(LessonType.id).where(
            LessonType.name == "Conversation",
        ),
    ) is None

    # No creation audit event should survive.
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.created",
        ),
    ) is None


def test_create_lesson_type_handles_unrelated_integrity_error(
    client,
    user_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    def fail_create(**kwargs):
        db.session.add(
            LessonType(
                name=kwargs["name"],
                duration_minutes=kwargs["duration_minutes"],
                slot_interval_minutes=kwargs["slot_interval_minutes"],
            ),
        )
        db.session.flush()

        raise _make_integrity_error(
            "some_other_constraint",
        )

    monkeypatch.setattr(
        "web.routes.admin.create_lesson_type_record",
        fail_create,
    )

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 500

    assert (
            b"Unable to create the lesson type. Please try again."
            in response.data
    )

    # The flushed insertion must have been rolled back.
    assert db.session.scalar(
        select(LessonType.id).where(
            LessonType.name == "Conversation",
        ),
    ) is None

    # No audit event should survive.
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.created",
        ),
    ) is None


def test_create_lesson_type_requires_fresh_login(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(
        client,
        admin,
        fresh=False,
    )

    response = client.post(
        "/admin/lesson-types/new",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].startswith(
        "/_test/reauthenticate",
    )


# ==================================================
# EDIT FORM
# ==================================================


def test_admin_can_view_lesson_type_edit_form(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
        duration_minutes=45,
        slot_interval_minutes=60,
    )
    login_as(client, admin)

    response = client.get(
        f"/admin/lesson-types/{lesson_type.id}/edit",
    )

    assert response.status_code == 200
    assert b"Edit lesson type" in response.data
    assert b'value="Conversation"' in response.data
    assert b'value="45"' in response.data
    assert b'value="60"' in response.data


def test_edit_lesson_type_returns_404_for_missing_record(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.get(
        "/admin/lesson-types/999999/edit",
    )

    assert response.status_code == 404


# ==================================================
# UPDATE LESSON TYPE
# ==================================================


def test_admin_can_update_lesson_type(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
        duration_minutes=60,
        slot_interval_minutes=60,
    )
    login_as(client, admin)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Intensive conversation",
            "description": "Advanced speaking practice.",
            "duration_minutes": "45",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 303
    assert response.headers["Location"].endswith(
        "/admin/lesson-types",
    )

    db.session.refresh(lesson_type)

    assert lesson_type.name == "Intensive conversation"
    assert lesson_type.description == "Advanced speaking practice."
    assert lesson_type.duration_minutes == 45
    assert lesson_type.slot_interval_minutes == 60

    audit = _get_lesson_type_audit(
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


def test_update_lesson_type_rejects_duplicate_name(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)

    lesson_type = lesson_type_factory(
        name="Conversation",
    )
    lesson_type_factory(
        name="Grammar",
    )

    db.session.commit()

    login_as(client, admin)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Grammar",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 409
    assert b"already exists" in response.data

    db.session.refresh(lesson_type)

    assert lesson_type.name == "Conversation"

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.updated",
        ),
    ) is None


def test_update_lesson_type_handles_database_name_conflict(
    client,
    user_factory,
    lesson_type_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)

    lesson_type = lesson_type_factory(
        name="Conversation",
    )

    lesson_type_id = lesson_type.id

    # Preserve the setup records before the route's rollback.
    db.session.commit()

    login_as(client, admin)

    def fail_update(
        lesson_type_id,
        **kwargs,
    ):
        item = db.session.get(
            LessonType,
            lesson_type_id,
        )

        # Simulate an update that has already been flushed.
        item.name = kwargs["name"]
        item.description = kwargs["description"]
        item.duration_minutes = kwargs["duration_minutes"]
        item.slot_interval_minutes = kwargs["slot_interval_minutes"]

        db.session.flush()

        # Simulate the unique-name constraint violation.
        raise _make_integrity_error(
            "lesson_types_name_key",
        )

    monkeypatch.setattr(
        "web.routes.admin.update_lesson_type_record",
        fail_update,
    )

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Updated conversation",
            "description": "Updated description.",
            "duration_minutes": "45",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 409

    assert b"already exists" in response.data

    # The original values must survive the rollback.
    db.session.refresh(lesson_type)

    assert lesson_type.name == "Conversation"
    assert lesson_type.description is None
    assert lesson_type.duration_minutes == 60
    assert lesson_type.slot_interval_minutes == 60

    # No update audit event should survive.
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.updated",
        ),
    ) is None


def test_update_lesson_type_handles_unrelated_integrity_error(
    client,
    user_factory,
    lesson_type_factory,
    monkeypatch,
):
    admin = _make_admin(user_factory)

    lesson_type = lesson_type_factory(
        name="Conversation",
    )

    # Preserve the setup records before the route's rollback.
    db.session.commit()

    login_as(client, admin)

    def fail_update(
        lesson_type_id,
        **kwargs,
    ):
        item = db.session.get(
            LessonType,
            lesson_type_id,
        )

        # Simulate a successful flush before the failure.
        item.name = kwargs["name"]
        item.description = kwargs["description"]
        item.duration_minutes = kwargs["duration_minutes"]
        item.slot_interval_minutes = kwargs["slot_interval_minutes"]

        db.session.flush()

        raise _make_integrity_error(
            "some_other_constraint",
        )

    monkeypatch.setattr(
        "web.routes.admin.update_lesson_type_record",
        fail_update,
    )

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Updated conversation",
            "description": "Updated description.",
            "duration_minutes": "45",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 500

    assert (
            b"Unable to update the lesson type. Please try again."
            in response.data
    )

    # The original values must survive the rollback.
    db.session.refresh(lesson_type)

    assert lesson_type.name == "Conversation"
    assert lesson_type.description is None
    assert lesson_type.duration_minutes == 60
    assert lesson_type.slot_interval_minutes == 60

    # No update audit event should survive.
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.updated",
        ),
    ) is None


def test_update_lesson_type_rejects_invalid_duration(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
    )
    login_as(client, admin)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": "90",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 400

    db.session.refresh(lesson_type)

    assert lesson_type.duration_minutes == 60

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.updated",
        ),
    ) is None


def test_update_lesson_type_handles_unchanged_values(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
        duration_minutes=60,
        slot_interval_minutes=60,
    )

    db.session.commit()

    login_as(client, admin)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Conversation",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"No changes were made to the lesson type." in response.data

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.updated",
        ),
    ) is None


def test_update_lesson_type_requires_fresh_login(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
    )
    login_as(
        client,
        admin,
        fresh=False,
    )

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/edit",
        data={
            "name": "Updated conversation",
            "description": "",
            "duration_minutes": "60",
            "slot_interval_minutes": "60",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].startswith(
        "/_test/reauthenticate",
    )


# ==================================================
# ACTIVATION AND DEACTIVATION
# ==================================================


def test_admin_can_deactivate_lesson_type(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
        is_active=True,
    )
    login_as(client, admin)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/deactivate",
    )

    assert response.status_code == 303

    db.session.refresh(lesson_type)

    assert lesson_type.is_active is False

    audit = _get_lesson_type_audit(
        "lesson_type.deactivated",
        lesson_type,
    )

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert audit.old_values == {"is_active": True}
    assert audit.new_values == {"is_active": False}


def test_admin_can_activate_lesson_type(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        name="Conversation",
        is_active=False,
    )
    login_as(client, admin)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/activate",
    )

    assert response.status_code == 303

    db.session.refresh(lesson_type)

    assert lesson_type.is_active is True

    audit = _get_lesson_type_audit(
        "lesson_type.activated",
        lesson_type,
    )

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert audit.old_values == {"is_active": False}
    assert audit.new_values == {"is_active": True}


def test_deactivating_lesson_type_requires_fresh_login(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        is_active=True,
    )
    login_as(
        client,
        admin,
        fresh=False,
    )

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/deactivate",
    )

    assert response.status_code == 302
    assert response.headers["Location"].startswith(
        "/_test/reauthenticate",
    )

    db.session.refresh(lesson_type)

    assert lesson_type.is_active is True


def test_status_change_handles_unchanged_status(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(
        is_active=True,
    )

    db.session.commit()

    login_as(client, admin)

    response = client.post(
        f"/admin/lesson-types/{lesson_type.id}/activate",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"The lesson type is already active." in response.data

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "lesson_type.activated",
        ),
    ) is None


def test_activation_returns_404_for_missing_lesson_type(
    client,
    user_factory,
):
    admin = _make_admin(user_factory)
    login_as(client, admin)

    response = client.post(
        "/admin/lesson-types/999999/activate",
    )

    assert response.status_code == 404


# ==================================================
# DELETION
# ==================================================


def test_admin_can_delete_unused_inactive_lesson_type_from_directory(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)

    lesson_type_factory(
        name="Unused lesson type",
        is_active=False,
    )

    login_as(client, admin)

    response = client.get("/admin/lesson-types")

    assert response.status_code == 200

    match = re.search(
        rb'<article class="lesson-type-card.*?</article>',
        response.data,
        re.DOTALL,
    )

    assert match is not None
    assert b"Delete" in match.group()

    assert re.search(
        rb'<button[^>]*\bdisabled\b[^>]*>\s*Delete',
        match.group(),
        re.DOTALL,
    ) is None


def test_admin_cannot_delete_lesson_type_with_packages_from_directory(
    client,
    user_factory,
    lesson_type_factory,
    package_factory,
):
    admin = _make_admin(user_factory)

    lesson_type = lesson_type_factory(
        name="English",
        is_active=False,
    )

    package_factory(
        lesson_type=lesson_type,
    )

    login_as(client, admin)

    response = client.get("/admin/lesson-types")

    assert response.status_code == 200

    match = re.search(
        rb'<article class="lesson-type-card.*?</article>',
        response.data,
        re.DOTALL,
    )

    assert match is not None

    assert re.search(
        rb'<button[^>]*\bdisabled\b[^>]*>\s*Delete',
        match.group(),
        re.DOTALL,
    ) is not None


def test_admin_cannot_delete_active_lesson_type_from_directory(
    client,
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)

    lesson_type_factory(
        name="Unused lesson type",
        is_active=True,
    )

    login_as(client, admin)

    response = client.get("/admin/lesson-types")

    assert response.status_code == 200

    match = re.search(
        rb'<article class="lesson-type-card.*?</article>',
        response.data,
        re.DOTALL,
    )

    assert match is not None

    assert re.search(
        rb'<button[^>]*\bdisabled\b[^>]*>\s*Delete',
        match.group(),
        re.DOTALL,
    ) is not None
