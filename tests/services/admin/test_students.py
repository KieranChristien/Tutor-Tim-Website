from datetime import timedelta

import pytest
from sqlalchemy import select

from tests.support.users import make_verified_user

from web import db
from web.models.audit_log import AuditLog
from web.models.auth import AuthToken, AuthTokenPurpose
from web.models.user import UserRole
from web.services.auth.tokens import issue_auth_token
from web.services.admin.students import (
    StudentNotFoundError,
    StudentStatusUnchangedError,
    set_student_active,
)


def test_deactivating_student_updates_account_and_revokes_tokens(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(user_factory)

    original_session_version = student.session_version

    issue_auth_token(
        user=student,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
        destination=student.email,
        expires_in=timedelta(hours=24),
    )

    set_student_active(
        student.id,
        is_active=False,
        actor=admin,
        reason="Account suspension requested.",
    )

    db.session.refresh(student)

    token = db.session.scalar(
        select(AuthToken).where(
            AuthToken.user_id == student.id,
            AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
        ),
    )

    assert student.is_active is False
    assert student.session_version == original_session_version + 1

    assert token is not None
    assert token.revoked_at is not None

    audit = db.session.scalar(
        select(AuditLog).where(
            AuditLog.actor_user_id == admin.id,
            AuditLog.action == "student.deactivated",
            AuditLog.entity_id == str(student.id),
        ),
    )

    assert audit is not None
    assert audit.old_values == {
        "is_active": True,
        "session_version": original_session_version,
    }
    assert audit.new_values == {
        "is_active": False,
        "session_version": original_session_version + 1,
    }
    assert audit.metadata_ == {
        "reason": "Account suspension requested.",
    }


def test_activating_student_records_activation_audit_event(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(
        user_factory,
        is_active=False,
    )

    set_student_active(
        student.id,
        is_active=True,
        actor=admin,
        reason="Suspension lifted.",
    )

    db.session.refresh(student)

    assert student.is_active is True

    audit = db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == "student.activated",
            AuditLog.entity_id == str(student.id),
        ),
    )

    assert audit is not None
    assert audit.metadata_ == {"reason": "Suspension lifted."}


def test_student_status_service_does_not_commit_caller_transaction(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(user_factory)

    student_id = student.id

    set_student_active(
        student_id,
        is_active=False,
        actor=admin,
        reason="Test transaction rollback.",
    )

    # The service must leave the transaction under caller control.
    db.session.rollback()

    assert db.session.get(type(student), student_id) is None

    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.entity_id == str(student_id),
            AuditLog.action == "student.deactivated",
        ),
    ) is None


def test_student_status_change_rejects_non_admin(
    user_factory,
):
    student = make_verified_user(user_factory)
    another_student = make_verified_user(user_factory)

    with pytest.raises(PermissionError):
        set_student_active(
            another_student.id,
            is_active=False,
            actor=student,
            reason="Not authorised.",
        )


def test_student_status_change_rejects_missing_student(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    with pytest.raises(StudentNotFoundError):
        set_student_active(
            999999,
            is_active=False,
            actor=admin,
            reason="Missing student.",
        )


def test_student_status_change_rejects_unchanged_status(
    user_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(user_factory)

    with pytest.raises(StudentStatusUnchangedError):
        set_student_active(
            student.id,
            is_active=True,
            actor=admin,
            reason="No actual change.",
        )


@pytest.mark.parametrize(
    "reason",
    [
        "",
        " ",
        "x" * 501,
        None,
        123,
    ],
)
def test_student_status_change_rejects_invalid_reason(
    user_factory,
    reason,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )
    student = make_verified_user(user_factory)

    with pytest.raises(ValueError):
        set_student_active(
            student.id,
            is_active=False,
            actor=admin,
            reason=reason,
        )
