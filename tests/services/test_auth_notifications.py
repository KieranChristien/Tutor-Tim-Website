from datetime import datetime, timezone

import pytest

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
        auth_notifications.queue_password_changed_notification(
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
