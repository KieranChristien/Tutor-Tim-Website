from __future__ import annotations

import hashlib

from cryptography.fernet import Fernet

from web.config.extensions import db
from web.models.audit_log import AuditLog
from web.models.auth import AuthToken, AuthTokenPurpose
from web.models.notification import (
    AuthNotificationTemplate,
    Notification,
    NotificationChannel,
)


def test_complete_email_registration_and_verification_flow(
    client,
    user_factory,
    app,
):
    """Test registration, email verification and subsequent login."""

    from web.models.user import User

    email = "registration-flow@example.com"

    password = "RegistrationPassword123"

    # --------------------------------------------------
    # 1. Register a new account.
    # --------------------------------------------------

    response = client.post(
        "/register",
        data={
            "name": "Registration Test",
            "email": email,
            "phone_number": "",
            "password": password,
            "timezone": "Africa/Johannesburg",
            "submit": "Submit",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303

    assert response.location.endswith(
        "/verification-pending",
    )

    # --------------------------------------------------
    # 2. Check the newly created user.
    # --------------------------------------------------

    user = db.session.scalar(
        db.select(User).where(
            User.email == email,
        ),
    )

    assert user is not None

    assert user.is_active is True

    assert user.email_verified_at is None

    assert user.phone_number is None

    # The registration browser should have a pending
    # verification session, not an authenticated session.
    with client.session_transaction() as browser_session:
        assert (
                browser_session["pending_verification_user_id"]
                == user.id
        )

        assert (
                browser_session["pending_verification_purpose"]
                == AuthTokenPurpose.VERIFY_EMAIL.value
        )

        assert "_user_id" not in browser_session

    # --------------------------------------------------
    # 3. Retrieve the verification token.
    # --------------------------------------------------

    token = db.session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
        ),
    )

    assert token is not None

    assert token.destination == email

    assert token.used_at is None

    assert token.revoked_at is None

    assert token.expires_at > token.created_at

    # --------------------------------------------------
    # 4. Retrieve the queued email notification.
    # --------------------------------------------------

    notification = db.session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key == AuthNotificationTemplate.EMAIL_VERIFICATION.value,
        ),
    )

    assert notification is not None

    assert notification.channel == NotificationChannel.EMAIL

    assert notification.recipient == email

    assert notification.payload["purpose"] == "verify_email"

    assert "encrypted_token" in notification.payload

    # --------------------------------------------------
    # 5. Decrypt the token as the email worker would.
    # --------------------------------------------------

    encrypted_token = (
        notification.payload["encrypted_token"]
    )

    raw_token = Fernet(
        app.config["AUTH_NOTIFICATION_FERNET_KEY"].encode("ascii"),
    ).decrypt(
        encrypted_token.encode("ascii"),
    ).decode("ascii")

    assert token.token_hash == hashlib.sha256(
        raw_token.encode("ascii"),
    ).hexdigest()

    # --------------------------------------------------
    # 6. Simulate the user opening the verification email.
    # --------------------------------------------------

    verification_response = client.get(
        "/verify-email",
        query_string={
            "token": raw_token,
        },
    )

    assert verification_response.status_code == 200

    assert b"Verify your email address" in (
        verification_response.data
    )

    # Opening the link must not consume the token.
    db.session.refresh(token)

    assert token.used_at is None

    # --------------------------------------------------
    # 7. Simulate clicking Confirm email address.
    # --------------------------------------------------

    confirmation_response = client.post(
        "/verify-email",
        query_string={
            "token": raw_token,
        },
        data={
            "submit": "Confirm",
        },
        follow_redirects=False,
    )

    assert confirmation_response.status_code == 303

    assert confirmation_response.location.endswith("/login")

    # --------------------------------------------------
    # 8. Check that the email was verified.
    # --------------------------------------------------

    db.session.refresh(user)
    db.session.refresh(token)

    assert user.email_verified_at is not None

    assert token.used_at is not None

    assert token.revoked_at is None

    # The verification session must have been cleared.
    with client.session_transaction() as browser_session:
        assert "pending_verification_user_id" not in browser_session

        assert "pending_verification_purpose" not in browser_session

        assert "_user_id" not in browser_session

    # --------------------------------------------------
    # 9. Verify the audit event.
    # --------------------------------------------------

    audit_event = db.session.scalar(
        db.select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.email.verified",
        ),
    )

    assert audit_event is not None

    # --------------------------------------------------
    # 10. Log in with the newly verified account.
    # --------------------------------------------------

    login_response = client.post(
        "/login",
        data={
            "email": email,
            "phone_number": "",
            "password": password,
            "submit": "Submit",
        },
        follow_redirects=False,
    )

    assert login_response.status_code == 303

    db.session.refresh(user)

    assert user.last_login_at is not None

    # --------------------------------------------------
    # 11. Confirm that the authenticated session works.
    # --------------------------------------------------

    with client.session_transaction() as browser_session:
        assert browser_session["_user_id"] == str(user.id)

        assert (
                "_password_hash_fingerprint"
                in browser_session
        )

    login_audit = db.session.scalar(
        db.select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.login.succeeded",
        ),
    )

    assert login_audit is not None
