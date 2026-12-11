from datetime import datetime, timezone

from tests.support.users import make_verified_user
from web.models.notification import AuthNotificationTemplate

from web.services import auth_notifications


def test_password_changed_notification_is_queued_for_verified_email(
    user_factory,
):
    user = make_verified_user(user_factory)

    changed_at = datetime.now(timezone.utc)

    notification = (
        auth_notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=changed_at,
        )
    )

    assert notification.user_id == user.id

    assert notification.recipient == user.email

    assert notification.template_key == AuthNotificationTemplate.PASSWORD_CHANGE_ALERT.value

    assert notification.payload == {
        "changed_at": changed_at.isoformat(),
    }

    assert "encrypted_token" not in notification.payload


def test_password_changed_notification_rejects_unverified_email(
    user_factory,
):
    user = make_verified_user(user_factory)

    user.email_verified_at = None

    from pytest import raises

    with raises(ValueError):
        auth_notifications.queue_password_changed_notification(
            user=user,
            destination=user.email,
            changed_at=datetime.now(timezone.utc),
        )


def test_password_changed_email_contains_recovery_link(
    user_factory,
    monkeypatch,
):
    user = make_verified_user(user_factory)

    changed_at = datetime.now(timezone.utc)

    notification = (
        auth_notifications.queue_password_changed_notification(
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

    assert "https://example.test/forgot-password" in (
        captured_email["text_part"]
    )

    assert "https://example.test/forgot-password" in (
        captured_email["html_part"]
    )

    assert "did not change your password" in (
        captured_email["text_part"]
    )

    assert notification.payload["delivered"] is True

    assert "encrypted_token" not in notification.payload
