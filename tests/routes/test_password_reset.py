from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from tests.support.users import make_verified_user
from web.extensions import db
from web.models.audit_log import AuditLog
from web.models.auth import AuthToken, AuthTokenPurpose
from web.models.notification import (
    AuthNotificationTemplate,
    Notification,
    NotificationChannel,
)
from web.security.passwords import (
    hash_password,
    password_hash_fingerprint,
    verify_password_hash,
)
from web.services.auth_tokens import issue_auth_token


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def configure_auth_recovery_test_environment(
    app,
    client,
    monkeypatch,
):
    """Configure test secrets and isolate rate-limit buckets."""

    monkeypatch.setitem(
        app.config,
        "AUTH_NOTIFICATION_FERNET_KEY",
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
    )

    monkeypatch.setitem(
        app.config,
        "PUBLIC_BASE_URL",
        "https://example.test",
    )


def issue_reset_token(user, *, lifetime=timedelta(minutes=30)):
    """Issue a reset token using the production token service."""
    return issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
        destination=user.email,
        expires_in=lifetime,
    )


def submit_password_reset(
    client,
    raw_token,
    *,
    password="NewSecurePassword456",
    confirmation=None,
):
    """Submit the password-reset form."""
    return client.post(
        f"/password-reset/{raw_token}",
        data={
            "password": password,
            "confirm_password": (
                confirmation if confirmation is not None else password
            ),
            "submit": "Reset password",
        },
        follow_redirects=False,
    )


def get_reset_token_for_user(user):
    return db.session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.RESET_PASSWORD,
        ),
    )


# ---------------------------------------------------------------------------
# Account-recovery entry point
# ---------------------------------------------------------------------------


def test_account_recovery_page_is_available_without_token(client):
    response = client.get("/account-recovery")

    assert response.status_code == 200

    assert b"Recover your Tutor Tim account" in response.data

    assert b"security notification" in response.data

    assert b'action="/account-recovery"' in response.data

    # Merely visiting the recovery page must not create credentials
    # or notifications, nor change account state.
    assert db.session.query(AuthToken).count() == 0

    assert db.session.query(Notification).count() == 0


def test_account_recovery_request_issues_fresh_reset_token(
    client,
    user_factory,
):
    user = make_verified_user(
        user_factory,
        email="recovery@example.com",
    )

    response = client.post(
        "/account-recovery",
        data={"email": user.email},
    )

    assert response.status_code == 200

    assert b"If an eligible account matches" in response.data

    token = get_reset_token_for_user(user)

    assert token is not None

    assert token.destination == user.email

    assert token.used_at is None

    assert token.revoked_at is None

    assert token.expires_at > token.created_at

    notification = db.session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key ==
            AuthNotificationTemplate.PASSWORD_RESET.value,
        ),
    )

    assert notification is not None

    assert notification.channel == NotificationChannel.EMAIL

    assert notification.recipient == user.email


def test_account_recovery_returns_same_generic_response_as_forgot_password(
    client,
):
    unknown_email = "does-not-exist@example.com"

    forgot_password_response = client.post(
        "/forgot-password",
        data={"email": unknown_email},
    )

    account_recovery_response = client.post(
        "/account-recovery",
        data={"email": unknown_email},
    )

    assert forgot_password_response.status_code == 200

    assert account_recovery_response.status_code == 200

    assert (
            forgot_password_response.data
            == account_recovery_response.data
    )

    assert (
            b"If an eligible account matches"
            in account_recovery_response.data
    )

    assert unknown_email.encode() not in account_recovery_response.data

    assert db.session.query(AuthToken).count() == 0

    assert db.session.query(Notification).count() == 0


# ---------------------------------------------------------------------------
# Forgot-password request
# ---------------------------------------------------------------------------


def test_forgot_password_returns_same_response_for_unknown_and_unverified_email(
    client,
    user_factory,
):
    """Unknown and unverified accounts receive identical responses."""

    unverified_user = user_factory(
        email="unverified@example.com",
    )

    unknown_email = "does-not-exist@example.com"

    unknown_response = client.post(
        "/forgot-password",
        data={
            "email": unknown_email,
        },
    )

    unverified_response = client.post(
        "/forgot-password",
        data={
            "email": unverified_user.email,
        },
    )

    assert unknown_response.status_code == 200
    assert unverified_response.status_code == 200

    # Both must receive the generic confirmation page.
    assert (
            b"If an eligible account matches"
            in unknown_response.data
    )

    assert (
            b"If an eligible account matches"
            in unverified_response.data
    )

    # Neither response should disclose the submitted address.
    assert unknown_email.encode() not in unknown_response.data

    assert (
            unverified_user.email.encode()
            not in unverified_response.data
    )

    # Both responses should be identical.
    assert unknown_response.data == unverified_response.data

    # Neither account should receive a recovery token.
    assert db.session.query(AuthToken).count() == 0

    assert db.session.query(Notification).count() == 0


def test_forgot_password_creates_token_and_encrypted_email_notification(
    client,
    user_factory,
    app,
):
    user = make_verified_user(
        user_factory,
        email="verified@example.com",
    )

    response = client.post(
        "/forgot-password",
        data={"email": user.email},
    )

    assert response.status_code == 200
    assert b"If an eligible account matches" in response.data

    token = get_reset_token_for_user(user)

    assert token is not None

    assert token.destination == user.email

    assert token.used_at is None

    assert token.revoked_at is None

    assert token.expires_at > token.created_at

    notification = db.session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key ==
            AuthNotificationTemplate.PASSWORD_RESET.value,
        ),
    )

    assert notification is not None

    assert notification.channel == NotificationChannel.EMAIL

    assert notification.recipient == user.email

    assert notification.payload["purpose"] == "reset_password"

    assert "encrypted_token" in notification.payload

    # The queue stores ciphertext, not the token hash or raw token.
    encrypted_token = notification.payload["encrypted_token"]

    assert encrypted_token != token.token_hash

    fernet_key = app.config["AUTH_NOTIFICATION_FERNET_KEY"]

    decrypted_token = Fernet(
        fernet_key.encode("ascii"),
    ).decrypt(
        encrypted_token.encode("ascii"),
    ).decode("ascii")

    assert token.token_hash == hashlib.sha256(
        decrypted_token.encode("ascii"),
    ).hexdigest()

    assert decrypted_token != token.token_hash


def test_forgot_password_does_not_issue_tokens_for_inactive_account(
    client,
    user_factory,
):
    user = make_verified_user(
        user_factory,
        email="inactive@example.com",
        is_active=False,
    )

    response = client.post(
        "/forgot-password",
        data={"email": user.email},
    )

    assert response.status_code == 200

    assert get_reset_token_for_user(user) is None

    notification = db.session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key ==
            AuthNotificationTemplate.PASSWORD_RESET.value,
        ),
    )

    assert notification is None


def test_repeated_forgot_password_request_observes_cooldown(
    client,
    user_factory,
):
    """A second request during the cooldown must not revoke the first link."""

    user = make_verified_user(user_factory)

    first_response = client.post(
        "/forgot-password",
        data={"email": user.email},
    )

    first_token = get_reset_token_for_user(user)

    second_response = client.post(
        "/forgot-password",
        data={"email": user.email},
    )

    assert first_response.status_code == 200

    assert second_response.status_code == 200

    tokens = db.session.scalars(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.RESET_PASSWORD,
        ),
    ).all()

    notifications = db.session.scalars(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key ==
            AuthNotificationTemplate.PASSWORD_RESET.value,
        ),
    ).all()

    assert len(tokens) == 1

    assert len(notifications) == 1

    assert tokens[0].id == first_token.id

    assert tokens[0].used_at is None

    assert tokens[0].revoked_at is None


# ---------------------------------------------------------------------------
# Reset-link inspection and validation
# ---------------------------------------------------------------------------


def test_password_reset_get_displays_form_without_consuming_token(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    raw_token = issue_reset_token(user)

    db.session.commit()

    response = client.get(f"/password-reset/{raw_token}")

    assert response.status_code == 200

    assert b"Choose a new password" in response.data

    token = get_reset_token_for_user(user)

    assert token is not None

    assert token.used_at is None

    assert token.revoked_at is None

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_password_reset_rejects_unknown_token(client):
    response = client.get("/password-reset/not-a-real-token")

    assert response.status_code == 200

    assert b"Invalid password reset link" in response.data

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_password_reset_rejects_expired_token(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    raw_token = issue_reset_token(user)

    token = get_reset_token_for_user(user)

    assert token is not None

    now = datetime.now(timezone.utc)

    token.created_at = now - timedelta(hours=1)

    token.expires_at = now - timedelta(minutes=1)

    db.session.commit()

    response = client.get(f"/password-reset/{raw_token}")

    assert response.status_code == 200

    assert b"Invalid password reset link" in response.data


def test_password_reset_rejects_token_for_wrong_purpose(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
        destination=user.email,
        expires_in=timedelta(minutes=30),
    )

    db.session.commit()

    response = client.get(f"/password-reset/{raw_token}")

    assert response.status_code == 200

    assert b"Invalid password reset link" in response.data


def test_password_reset_rejects_token_if_destination_is_no_longer_current_email(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    raw_token = issue_reset_token(user)

    token = get_reset_token_for_user(user)

    assert token is not None

    token.destination = "old-address@example.com"

    db.session.commit()

    response = client.get(f"/password-reset/{raw_token}")

    assert response.status_code == 200

    assert b"Invalid password reset link" in response.data


def test_password_reset_rejects_token_if_email_is_no_longer_verified(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    raw_token = issue_reset_token(user)

    user.email_verified_at = None

    db.session.commit()

    response = client.get(f"/password-reset/{raw_token}")

    assert response.status_code == 200

    assert b"Invalid password reset link" in response.data


# ---------------------------------------------------------------------------
# Password reset operation
# ---------------------------------------------------------------------------


def test_password_reset_rejects_mismatched_password_confirmation(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    original_hash = hash_password("OriginalPassword123")

    user.password_hash = original_hash

    raw_token = issue_reset_token(user)

    db.session.commit()

    response = submit_password_reset(
        client,
        raw_token,
        password="NewSecurePassword456",
        confirmation="DifferentPassword789",
    )

    assert response.status_code == 200

    assert b"Your passwords do not match" in response.data

    # Token-bearing pages must not be cached or used as referrers,
    # including when form validation fails.
    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["Referrer-Policy"] == "no-referrer"

    db.session.refresh(user)

    token = get_reset_token_for_user(user)

    assert user.password_hash == original_hash

    assert token is not None

    assert token.used_at is None

    assert token.revoked_at is None


def test_password_reset_rejects_password_below_minimum_length(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    original_hash = hash_password("OriginalPassword123")

    user.password_hash = original_hash

    raw_token = issue_reset_token(user)

    db.session.commit()

    response = submit_password_reset(
        client,
        raw_token,
        password="short",
        confirmation="short",
    )

    assert response.status_code == 200

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["Referrer-Policy"] == "no-referrer"

    db.session.refresh(user)

    token = get_reset_token_for_user(user)

    assert user.password_hash == original_hash

    assert token is not None

    assert token.used_at is None


def test_password_reset_updates_password_consumes_token_and_records_audit(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    original_password = "OriginalPassword123"

    new_password = "NewSecurePassword456"

    user.password_hash = hash_password(original_password)

    raw_token = issue_reset_token(user)

    db.session.commit()

    response = submit_password_reset(
        client,
        raw_token,
        password=new_password,
    )

    assert response.status_code == 303

    assert response.location.endswith("/login")

    db.session.refresh(user)

    assert verify_password_hash(user.password_hash, new_password)

    assert not verify_password_hash(
        user.password_hash,
        original_password,
    )

    token = get_reset_token_for_user(user)

    assert token is not None

    assert token.used_at is not None

    assert token.revoked_at is None

    audit_event = db.session.scalar(
        db.select(AuditLog).where(
            AuditLog.action == "auth.password_reset.succeeded",
            AuditLog.entity_type == "user",
            AuditLog.entity_id == str(user.id),
        ),
    )

    assert audit_event is not None

    assert audit_event.metadata_["method"] == "email_token"

    # The reset route clears the current browser session.
    with client.session_transaction() as browser_session:
        assert "_user_id" not in browser_session

        assert "_password_hash_fingerprint" not in browser_session


def test_password_reset_token_cannot_be_reused(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    raw_token = issue_reset_token(user)

    db.session.commit()

    first_response = submit_password_reset(client, raw_token)

    second_response = client.get(f"/password-reset/{raw_token}")

    assert first_response.status_code == 303

    assert second_response.status_code == 200

    assert b"Invalid password reset link" in second_response.data


def test_password_reset_revokes_other_outstanding_auth_tokens(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    reset_raw_token = issue_reset_token(user)

    other_raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.CHANGE_EMAIL,
        destination="new-address@example.com",
        expires_in=timedelta(minutes=30),
    )

    db.session.commit()

    response = submit_password_reset(client, reset_raw_token)

    assert response.status_code == 303

    other_token = db.session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.CHANGE_EMAIL,
        ),
    )

    assert other_token is not None

    assert other_token.revoked_at is not None

    assert other_token.used_at is None

    # The old contact-change token is no longer inspectable/consumable.
    from web.services.auth_tokens import inspect_auth_token

    assert inspect_auth_token(
        raw_token=other_raw_token,
        purpose=AuthTokenPurpose.CHANGE_EMAIL,
    ) is None


def test_password_reset_invalidates_sessions_created_with_old_password_hash(
    app,
    user_factory,
):
    """Sessions carrying the old password fingerprint must stop loading."""

    from flask import session

    from web.routes.auth import load_user

    user = make_verified_user(user_factory)

    user.password_hash = hash_password("OriginalPassword123")

    db.session.flush()

    old_fingerprint = password_hash_fingerprint(user.password_hash)

    with app.test_request_context():
        session["_password_hash_fingerprint"] = old_fingerprint

        session["_session_version"] = user.session_version

        assert load_user(str(user.id)) is user

        user.password_hash = hash_password("NewSecurePassword456")

        db.session.flush()

        assert load_user(str(user.id)) is None


# ---------------------------------------------------------------------------
# Notification delivery
# ---------------------------------------------------------------------------


def test_password_reset_email_handler_sends_link_and_scrubs_encrypted_token(
    app,
    user_factory,
    monkeypatch,
):
    from web.services.auth_notifications import (
        handle_auth_email_notification,
        queue_password_reset_notification,
    )

    user = make_verified_user(user_factory)

    raw_token = issue_reset_token(user)

    notification = queue_password_reset_notification(
        user=user,
        destination=user.email,
        raw_token=raw_token,
    )

    sent = {}

    def fake_send_transactional_email(**kwargs):
        sent.update(kwargs)
        return "test-mailjet-message-id"

    monkeypatch.setattr(
        "web.services.auth_notifications.send_transactional_email",
        fake_send_transactional_email,
    )

    message_id = handle_auth_email_notification(notification)

    assert message_id == "test-mailjet-message-id"

    assert sent["recipient"] == user.email

    assert sent["subject"] == "Reset your Tutor Tim password"

    assert f"/password-reset/{raw_token}" in sent["text_part"]

    assert f"/password-reset/{raw_token}" in sent["html_part"]

    assert (
            app.config["PUBLIC_BASE_URL"].rstrip("/")
            in sent["text_part"]
    )

    # The handler should erase the encrypted token after successful delivery.
    assert "encrypted_token" not in notification.payload

    assert notification.payload.get("delivered") is True


def test_password_reset_email_handler_rejects_non_email_notification(
    user_factory,
):
    from web.models.notification import Notification

    from web.services.auth_notifications import (
        handle_auth_email_notification,
    )

    user = make_verified_user(user_factory)

    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.SMS,
        recipient="+27123456789",
        template_key=AuthNotificationTemplate.PASSWORD_RESET.value,
        payload={"encrypted_token": "not-used"},
        idempotency_key="auth-reset-sms-test",
    )

    with pytest.raises(ValueError, match="only supports email"):
        handle_auth_email_notification(notification)
