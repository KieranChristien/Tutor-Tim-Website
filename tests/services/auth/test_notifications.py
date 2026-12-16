from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from tests.support.users import make_verified_user
from web import db
from web.models.auth import AuthTokenPurpose

from web.models.notification import AuthNotificationTemplate, Notification
from web.services.auth import notifications


def test_password_changed_notification_is_queued_for_verified_email(
    user_factory,
):
    user = make_verified_user(user_factory)

    changed_at = datetime.now(timezone.utc)

    notification = (
        notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=changed_at,
        )
    )

    assert notification.user_id == user.id

    assert notification.recipient == user.email

    assert notification.template_key == (
        AuthNotificationTemplate.PASSWORD_CHANGE_ALERT.value
    )

    assert notification.payload == {
        "changed_at": changed_at.isoformat(),
    }


def test_password_changed_notification_rejects_unverified_email(
    user_factory,
):
    user = make_verified_user(user_factory)

    user.email_verified_at = None

    with pytest.raises(ValueError):
        notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=datetime.now(timezone.utc),
        )


def test_password_changed_email_contains_recovery_link(
    user_factory,
    app,
    monkeypatch,
):
    user = make_verified_user(user_factory)

    changed_at = datetime.now(timezone.utc)

    notification = (
        notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=changed_at,
        )
    )

    captured_email = {}

    def fake_send_transactional_email(**kwargs):
        captured_email.update(kwargs)
        return "test-mailjet-message-123"

    monkeypatch.setattr(
        notifications,
        "send_transactional_email",
        fake_send_transactional_email,
    )

    message_id = notifications.handle_auth_email_notification(
        notification,
    )

    assert message_id == "test-mailjet-message-123"

    assert captured_email["recipient"] == user.email

    assert captured_email["subject"] == (
        "Your Tutor Tim password was changed"
    )

    expected_url = (
        f"{app.config['PUBLIC_BASE_URL'].rstrip('/')}"
        "/account-recovery"
    )

    assert expected_url in captured_email["text_part"]

    assert expected_url in captured_email["html_part"]

    assert "/password-reset/" not in captured_email["text_part"]

    assert "/password-reset/" not in captured_email["html_part"]

    assert "/forgot-password" not in captured_email["text_part"]

    assert "/forgot-password" not in captured_email["html_part"]

    assert "Recover my account" in captured_email["html_part"]

    assert "verified email address" in captured_email["text_part"]

    assert "did not change your password" in (
        captured_email["text_part"]
    )

    # The security notification does not contain a reset token.
    # After successful delivery, only delivery metadata remains.
    assert notification.payload == {
        "delivered": True,
        "changed_at": changed_at.isoformat(),
    }


def test_email_change_confirmation_notification_sends_link_and_scrubs_token(
    user_factory,
    app,
    monkeypatch,
):
    user = make_verified_user(user_factory)

    new_email = "new-address@example.com"
    raw_token = "email-change-test-token"

    notification = notifications.queue_email_change_notification(
        user=user,
        destination=new_email,
        raw_token=raw_token,
    )

    encrypted_token = notification.payload["encrypted_token"]

    # The notification must store an encrypted token.
    assert encrypted_token != raw_token

    assert Fernet(
        app.config["AUTH_NOTIFICATION_FERNET_KEY"].encode("ascii"),
    ).decrypt(
        encrypted_token.encode("ascii"),
    ).decode("ascii") == raw_token

    captured_email = {}

    def fake_send_transactional_email(**kwargs):
        captured_email.update(kwargs)
        return "test-confirmation-message-123"

    monkeypatch.setattr(
        notifications,
        "send_transactional_email",
        fake_send_transactional_email,
    )

    message_id = notifications.handle_auth_email_notification(
        notification,
    )

    assert message_id == "test-confirmation-message-123"

    assert captured_email["recipient"] == new_email

    assert captured_email["subject"] == (
        "Confirm your new Tutor Tim email address"
    )

    expected_url = (
        f"{app.config['PUBLIC_BASE_URL'].rstrip('/')}"
        f"/confirm-email-change?token={raw_token}"
    )

    assert expected_url in captured_email["text_part"]
    assert expected_url in captured_email["html_part"]

    # Confirm the notification payload no longer contains the token.
    assert notification.payload == {
        "purpose": AuthTokenPurpose.CHANGE_EMAIL.value,
        "delivered": True,
    }


def test_email_change_recovery_notification_sends_link_and_scrubs_token(
    user_factory,
    app,
    monkeypatch,
):
    user = make_verified_user(
        user_factory,
        email="original@example.com",
    )

    proposed_email = "new-address@example.com"
    raw_token = "email-recovery-test-token"

    notification = notifications.queue_email_recovery_notification(
        user=user,
        destination=user.email,
        raw_token=raw_token,
        proposed_email=proposed_email,
    )

    encrypted_token = notification.payload["encrypted_token"]

    # The recovery token must be encrypted while queued.
    assert encrypted_token != raw_token

    assert Fernet(
        app.config["AUTH_NOTIFICATION_FERNET_KEY"].encode("ascii"),
    ).decrypt(
        encrypted_token.encode("ascii"),
    ).decode("ascii") == raw_token

    captured_email = {}

    def fake_send_transactional_email(**kwargs):
        captured_email.update(kwargs)
        return "test-recovery-message-123"

    monkeypatch.setattr(
        notifications,
        "send_transactional_email",
        fake_send_transactional_email,
    )

    message_id = notifications.handle_auth_email_notification(
        notification,
    )

    assert message_id == "test-recovery-message-123"

    assert captured_email["recipient"] == user.email

    assert captured_email["subject"] == (
        "Important: Email address change requested"
    )

    expected_url = (
        f"{app.config['PUBLIC_BASE_URL'].rstrip('/')}"
        f"/recover-email-change?token={raw_token}"
    )

    assert expected_url in captured_email["text_part"]
    assert expected_url in captured_email["html_part"]

    assert proposed_email in captured_email["text_part"]
    assert proposed_email in captured_email["html_part"]

    # The encrypted token must be removed after delivery.
    assert notification.payload == {
        "purpose": AuthTokenPurpose.REVERT_EMAIL_CHANGE.value,
        "delivered": True,
    }


def test_queuing_auth_notification_does_not_commit_caller_transaction(
    user_factory,
):
    user = make_verified_user(user_factory)

    notification = notifications.queue_password_changed_notification(
        user=user,
        destination=user.email,
        changed_at=datetime.now(timezone.utc),
    )

    idempotency_key = notification.idempotency_key

    db.session.rollback()

    persisted = db.session.scalar(
        select(Notification).where(
            Notification.idempotency_key == idempotency_key,
        ),
    )

    assert persisted is None
