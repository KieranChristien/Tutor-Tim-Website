from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from tests.support.authentication import make_auth_user
from web import db
from web.models.audit_log import AuditLog
from web.models.auth import (
    AuthToken,
    AuthTokenPurpose,
)

from web.services.auth_tokens import issue_auth_token


# ==================================================
# HELPERS
# ==================================================

def issue_verification_token(user):
    """Create an email verification token for a user."""

    return issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
        destination=user.email,
        expires_in=timedelta(hours=24),
    )


def submit_email_verification(
        client,
        raw_token,
):
    """Submit the actual email verification route."""

    return client.post(
        "/verify-email",
        query_string={
            "token": raw_token,
        },
        data={
            "submit": "Confirm",
        },
        follow_redirects=False,
    )


# ==================================================
# EMAIL VERIFICATION TOKEN SECURITY
# ==================================================

def test_verification_get_does_not_consume_token(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    raw_token = issue_verification_token(user)

    token = db.session.scalar(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
        )
    )

    assert token is not None

    response = client.get(
        "/verify-email",
        query_string={
            "token": raw_token,
        },
    )

    assert response.status_code == 200

    db.session.refresh(token)

    assert token.used_at is None


def test_verification_rejects_wrong_purpose_token(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
        destination=user.email,
        expires_in=timedelta(minutes=30),
    )

    response = client.get(
        "/verify-email",
        query_string={
            "token": raw_token,
        },
    )

    assert response.status_code == 200

    assert b"Invalid verification link" in response.data


def test_verification_rejects_expired_token(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    raw_token = issue_verification_token(user)

    token = db.session.scalar(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
        )
    )

    assert token is not None

    now = datetime.now(timezone.utc)

    token.created_at = now - timedelta(hours=2)

    token.expires_at = now - timedelta(minutes=1)

    db.session.commit()

    response = client.get(
        "/verify-email",
        query_string={
            "token": raw_token,
        },
    )

    assert response.status_code == 200

    assert b"Invalid verification link" in response.data


def test_verification_rejects_token_for_changed_email_address(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    raw_token = issue_verification_token(user)

    token = db.session.scalar(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
        )
    )

    assert token is not None

    # Simulate the email address changing after token issuance.
    user.email = "new-address@example.test"

    db.session.commit()

    response = submit_email_verification(
        client,
        raw_token,
    )

    assert response.status_code == 200

    assert b"Verification failed" in response.data

    db.session.refresh(user)
    db.session.refresh(token)

    assert user.email == "new-address@example.test"

    assert user.email_verified_at is None

    # Failed verification must not permanently consume the token.
    assert token.used_at is None


def test_verification_rejects_deactivated_account(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    raw_token = issue_verification_token(user)

    token = db.session.scalar(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
        )
    )

    assert token is not None

    user.is_active = False

    db.session.commit()

    response = submit_email_verification(
        client,
        raw_token,
    )

    assert response.status_code == 200

    assert b"Verification failed" in response.data

    db.session.refresh(user)
    db.session.refresh(token)

    assert user.email_verified_at is None

    # The entire failed verification transaction is rolled back.
    assert token.used_at is None


def test_successful_verification_consumes_token_and_records_audit(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    raw_token = issue_verification_token(user)

    response = submit_email_verification(
        client,
        raw_token,
    )

    assert response.status_code == 303

    assert response.location.endswith("/login")

    db.session.refresh(user)

    assert user.email_verified_at is not None

    token = db.session.scalar(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
        )
    )

    assert token is not None

    assert token.used_at is not None

    audit_event = db.session.scalar(
        select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.email.verified",
        )
    )

    assert audit_event is not None


def test_verification_token_cannot_be_replayed(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    raw_token = issue_verification_token(user)

    first_response = submit_email_verification(
        client,
        raw_token,
    )

    second_response = submit_email_verification(
        client,
        raw_token,
    )

    assert first_response.status_code == 303

    assert second_response.status_code == 200

    assert b"Verification failed" in second_response.data

    db.session.refresh(user)

    assert user.email_verified_at is not None

    audit_count = db.session.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.email.verified",
        )
    )

    assert audit_count == 1
