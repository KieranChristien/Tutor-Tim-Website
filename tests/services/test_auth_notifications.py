from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet

from tests.support.users import make_verified_user

from web.models.auth import AuthTokenPurpose
from web.models.notification import AuthNotificationTemplate
from web.services import auth_notifications
from web.services.auth_tokens import issue_auth_token


def test_password_changed_notification_is_queued_for_verified_email(
    user_factory,
    app,
):
    user = make_verified_user(user_factory)

    changed_at = datetime.now(timezone.utc)

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
        destination=user.email,
        expires_in=timedelta(minutes=30),
    )

    notification = (
        auth_notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=changed_at,
            raw_token=raw_token,
        )
    )

    assert notification.user_id == user.id

    assert notification.recipient == user.email

    assert notification.template_key == (
        AuthNotificationTemplate.PASSWORD_CHANGE_ALERT.value
    )

    assert notification.payload["changed_at"] == changed_at.isoformat()

    assert notification.payload["purpose"] == (
        AuthTokenPurpose.RESET_PASSWORD.value
    )

    assert "encrypted_token" in notification.payload

    encrypted_token = notification.payload["encrypted_token"]

    assert encrypted_token != raw_token

    decrypted_token = Fernet(
        app.config["AUTH_NOTIFICATION_FERNET_KEY"].encode("ascii"),
    ).decrypt(
        encrypted_token.encode("ascii"),
    ).decode("ascii")

    assert decrypted_token == raw_token


def test_password_changed_notification_rejects_unverified_email(
    user_factory,
):
    user = make_verified_user(user_factory)

    user.email_verified_at = None

    import pytest

    with pytest.raises(ValueError):
        auth_notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=datetime.now(timezone.utc),
            raw_token="unused-test-token",
        )


def test_password_changed_email_contains_recovery_link(
    user_factory,
    app,
    monkeypatch,
):
    user = make_verified_user(user_factory)

    changed_at = datetime.now(timezone.utc)

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
        destination=user.email,
        expires_in=timedelta(minutes=30),
    )

    notification = (
        auth_notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=changed_at,
            raw_token=raw_token,
        )
    )

    captured_email = {}

    def fake_send_transactional_email(**kwargs):
        captured_email.update(kwargs)
        return "test-mailjet-message-123"

    monkeypatch.setattr(
        auth_notifications,
        "send_transactional_email",
        fake_send_transactional_email,
    )

    message_id = auth_notifications.handle_auth_email_notification(
        notification,
    )

    assert message_id == "test-mailjet-message-123"

    assert captured_email["recipient"] == user.email

    assert captured_email["subject"] == (
        "Your Tutor Tim password was changed"
    )

    expected_url = (
        f"https://example.test/password-reset/{raw_token}"
    )

    assert expected_url in captured_email["text_part"]

    assert expected_url in captured_email["html_part"]

    assert "/forgot-password" not in captured_email["text_part"]

    assert "/forgot-password" not in captured_email["html_part"]

    assert "Reset my password" in captured_email["html_part"]

    assert "expires in 30 minutes" in (
        captured_email["text_part"]
    )

    assert "did not change your password" in (
        captured_email["text_part"]
    )

    # Successfully delivered notifications must no longer
    # retain their encrypted recovery token.
    assert notification.payload == {
        "purpose": AuthTokenPurpose.RESET_PASSWORD.value,
        "delivered": True,
    }
