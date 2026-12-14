from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy import func, select

from scripts import provision_admin

from web import db
from web.models.audit_log import AuditActorType, AuditLog
from web.models.user import User, UserRole

from tests.support.users import make_verified_user


# ==================================================
# FIXTURES
# ==================================================

@pytest.fixture
def provision_command(app, monkeypatch):
    """
    Run the provisioning command against the pytest application
    rather than creating a separate production application.
    """

    monkeypatch.setattr(
        provision_admin,
        "create_app",
        lambda: app,
    )

    def run(email: str, *, confirm: bool = True) -> int:
        arguments = [email]

        if confirm:
            arguments.append("--confirm")

        return provision_admin.main(arguments)

    return run


# ==================================================
# TEST HELPERS
# ==================================================

def refresh_database_session():
    """Clear cached ORM state after the provisioning command runs."""

    db.session.expire_all()


def get_first_admin_audit_events() -> list[AuditLog]:
    """Return audit events created by first-admin provisioning."""

    return db.session.scalars(
        select(AuditLog).where(
            AuditLog.action
            == provision_admin.FIRST_ADMIN_AUDIT_ACTION,
        ),
    ).all()


# ==================================================
# SUCCESSFUL PROVISIONING
# ==================================================

def test_provisions_first_admin_successfully(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="admin@example.com",
    )

    original_user_id = user.id
    original_session_version = user.session_version

    # Make the user visible to the separate application context
    # used by the command.
    db.session.commit()

    exit_code = provision_command("admin@example.com")

    assert exit_code == 0

    refresh_database_session()

    updated_user = db.session.get(User, original_user_id)

    assert updated_user is not None
    assert updated_user.role == UserRole.ADMIN
    assert updated_user.session_version == original_session_version + 1

    audit_events = get_first_admin_audit_events()

    assert len(audit_events) == 1

    audit_event = audit_events[0]

    assert audit_event.actor_type == AuditActorType.SYSTEM
    assert bool(audit_event.actor_user_id is None)

    assert audit_event.action == (
        provision_admin.FIRST_ADMIN_AUDIT_ACTION
    )

    assert audit_event.entity_type == "user"
    assert audit_event.entity_id == str(original_user_id)

    assert audit_event.old_values == {
        "role": UserRole.STUDENT.value,
        "session_version": original_session_version,
    }

    assert audit_event.new_values == {
        "role": UserRole.ADMIN.value,
        "session_version": original_session_version + 1,
    }

    assert audit_event.metadata_ == {
        "provisioning_method": "cli",
        "target_email": "admin@example.com",
    }


# ==================================================
# EMAIL NORMALISATION
# ==================================================

def test_normalises_email_before_lookup(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="admin@example.com",
    )

    user_id = user.id

    db.session.commit()

    exit_code = provision_command(
        "  ADMIN@EXAMPLE.COM  ",
    )

    assert exit_code == 0

    refresh_database_session()

    updated_user = db.session.get(User, user_id)

    assert updated_user is not None
    assert updated_user.role == UserRole.ADMIN

    audit_events = get_first_admin_audit_events()

    assert len(audit_events) == 1
    assert audit_events[0].metadata_["target_email"] == (
        "admin@example.com"
    )


# ==================================================
# CONFIRMATION
# ==================================================

def test_requires_confirmation(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="admin@example.com",
    )

    user_id = user.id

    db.session.commit()

    with pytest.raises(SystemExit) as exc_info:
        provision_command(
            "admin@example.com",
            confirm=False,
        )

    assert exc_info.value.code == 2

    refresh_database_session()

    unchanged_user = db.session.get(User, user_id)

    assert unchanged_user is not None
    assert unchanged_user.role == UserRole.STUDENT
    assert unchanged_user.session_version == 1

    assert get_first_admin_audit_events() == []


# ==================================================
# EXISTING ADMINISTRATOR
# ==================================================

def test_refuses_if_an_admin_already_exists(
    user_factory,
    provision_command,
):
    existing_admin = make_verified_user(
        user_factory,
        email="existing-admin@example.com",
        role=UserRole.ADMIN,
    )

    target_user = make_verified_user(
        user_factory,
        email="new-admin@example.com",
    )

    existing_admin_id = existing_admin.id
    target_user_id = target_user.id

    db.session.commit()

    exit_code = provision_command("new-admin@example.com")

    assert exit_code == 1

    refresh_database_session()

    unchanged_admin = db.session.get(User, existing_admin_id)
    unchanged_target = db.session.get(User, target_user_id)

    assert unchanged_admin is not None
    assert unchanged_admin.role == UserRole.ADMIN

    assert unchanged_target is not None
    assert unchanged_target.role == UserRole.STUDENT
    assert unchanged_target.session_version == 1

    assert get_first_admin_audit_events() == []


# ==================================================
# MISSING ACCOUNT
# ==================================================

def test_refuses_if_target_account_does_not_exist(
    provision_command,
):
    exit_code = provision_command(
        "missing@example.com",
    )

    assert exit_code == 1
    assert get_first_admin_audit_events() == []


# ==================================================
# INACTIVE ACCOUNT
# ==================================================

def test_refuses_inactive_account(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="inactive@example.com",
        is_active=False,
    )

    user_id = user.id

    db.session.commit()

    exit_code = provision_command("inactive@example.com")

    assert exit_code == 1

    refresh_database_session()

    unchanged_user = db.session.get(User, user_id)

    assert unchanged_user is not None
    assert unchanged_user.role == UserRole.STUDENT
    assert unchanged_user.is_active is False

    assert get_first_admin_audit_events() == []


# ==================================================
# DELETED ACCOUNT
# ==================================================

def test_refuses_deleted_account(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="deleted@example.com",
    )

    user_id = user.id

    # Ensure the deletion timestamp is later than updated_at.
    user.deleted_at = (
        datetime.now(timezone.utc) + timedelta(minutes=1)
    )

    db.session.flush()
    db.session.commit()

    exit_code = provision_command("deleted@example.com")

    assert exit_code == 1

    refresh_database_session()

    unchanged_user = db.session.get(User, user_id)

    assert unchanged_user is not None
    assert unchanged_user.role == UserRole.STUDENT
    assert unchanged_user.deleted_at is not None

    assert get_first_admin_audit_events() == []


# ==================================================
# ANONYMISED ACCOUNT
# ==================================================

def test_refuses_anonymised_account(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="anonymised@example.com",
    )

    user_id = user.id

    deleted_at = (
        datetime.now(timezone.utc) + timedelta(minutes=1)
    )

    user.deleted_at = deleted_at
    user.anonymized_at = deleted_at + timedelta(minutes=1)

    db.session.flush()
    db.session.commit()

    exit_code = provision_command("anonymised@example.com")

    assert exit_code == 1

    refresh_database_session()

    unchanged_user = db.session.get(User, user_id)

    assert unchanged_user is not None
    assert unchanged_user.role == UserRole.STUDENT
    assert unchanged_user.deleted_at is not None
    assert unchanged_user.anonymized_at is not None

    assert get_first_admin_audit_events() == []


# ==================================================
# UNVERIFIED EMAIL
# ==================================================

def test_refuses_unverified_account(
    user_factory,
    provision_command,
):
    # Deliberately use user_factory rather than make_verified_user.
    # This account must have email_verified_at set to None.
    user = user_factory(
        email="unverified@example.com",
    )

    user_id = user.id

    assert user.email_verified_at is None

    db.session.commit()

    exit_code = provision_command("unverified@example.com")

    assert exit_code == 1

    refresh_database_session()

    unchanged_user = db.session.get(User, user_id)

    assert unchanged_user is not None
    assert unchanged_user.role == UserRole.STUDENT
    assert unchanged_user.email_verified_at is None

    assert get_first_admin_audit_events() == []


# ==================================================
# DATA PRESERVATION
# ==================================================

def test_preserves_other_users_and_existing_data(
    user_factory,
    provision_command,
):
    target_user = make_verified_user(
        user_factory,
        email="admin@example.com",
    )

    other_user = make_verified_user(
        user_factory,
        email="student@example.com",
    )

    target_user_id = target_user.id
    other_user_id = other_user.id

    original_user_count = db.session.scalar(
        select(func.count()).select_from(User),
    )

    other_user_original_role = other_user.role
    other_user_original_session_version = other_user.session_version

    db.session.commit()

    exit_code = provision_command("admin@example.com")

    assert exit_code == 0

    refresh_database_session()

    updated_target = db.session.get(User, target_user_id)
    unchanged_other = db.session.get(User, other_user_id)

    assert updated_target is not None
    assert updated_target.role == UserRole.ADMIN

    assert unchanged_other is not None
    assert unchanged_other.role == other_user_original_role

    assert unchanged_other.session_version == (
        other_user_original_session_version
    )

    updated_user_count = db.session.scalar(
        select(func.count()).select_from(User),
    )

    assert updated_user_count == original_user_count


# ==================================================
# NO AUDIT EVENT ON FAILURE
# ==================================================

def test_failed_provisioning_does_not_create_audit_event(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="inactive@example.com",
        is_active=False,
    )

    user_id = user.id

    db.session.commit()

    exit_code = provision_command("inactive@example.com")

    assert exit_code == 1

    refresh_database_session()

    unchanged_user = db.session.get(User, user_id)

    assert unchanged_user is not None
    assert unchanged_user.role == UserRole.STUDENT

    assert get_first_admin_audit_events() == []


# ==================================================
# SECOND PROVISIONING ATTEMPT
# ==================================================

def test_rejects_second_provisioning_attempt(
    user_factory,
    provision_command,
):
    user = make_verified_user(
        user_factory,
        email="admin@example.com",
    )

    user_id = user.id

    db.session.commit()

    # First attempt should succeed.
    first_exit_code = provision_command("admin@example.com")

    assert first_exit_code == 0

    refresh_database_session()

    promoted_user = db.session.get(User, user_id)

    assert promoted_user is not None
    assert promoted_user.role == UserRole.ADMIN

    # Second attempt must fail because an administrator now exists.
    second_exit_code = provision_command("admin@example.com")

    assert second_exit_code == 1

    refresh_database_session()

    promoted_user = db.session.get(User, user_id)

    assert promoted_user is not None
    assert promoted_user.role == UserRole.ADMIN

    # Only the successful attempt should have created an audit event.
    assert len(get_first_admin_audit_events()) == 1