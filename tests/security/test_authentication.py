from datetime import datetime, timedelta, timezone

import pytest

from sqlalchemy import func, select

from web import db
from web.models.audit_log import AuditLog
from web.models.auth import (
    AuthToken,
    AuthTokenPurpose,
)

from web.routes.auth import (
    _is_safe_url,
    load_user,
)

from web.security.passwords import (
    hash_password,
    password_hash_fingerprint,
)

from web.services.auth_tokens import issue_auth_token

# ==================================================
# HELPERS
# ==================================================

TEST_PASSWORD = "CorrectHorseBatteryStaple123"


def make_auth_user(
        user_factory,
        *,
        email="security@example.com",
        verified=True,
        is_active=True,
):
    """Create an account with a real password hash."""

    user = user_factory(
        email=email,
        is_active=is_active,
    )

    user.password_hash = hash_password(
        TEST_PASSWORD,
    )

    if verified:
        user.email_verified_at = datetime.now(
            timezone.utc,
        )

    db.session.flush()

    return user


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
# SAFE REDIRECT VALIDATION
# ==================================================

@pytest.mark.parametrize(
    "target",
    [
        "/",
        "/privacy",
        "/login",
        "/privacy?section=terms",
        "/search?q=English%20lessons",
        "/account/profile",
    ],
)
def test_safe_local_redirects_are_accepted(
        target,
):
    assert _is_safe_url(target) is True


@pytest.mark.parametrize(
    "target",
    [
        None,
        "",
        "https://attacker.example",
        "http://attacker.example",
        "//attacker.example",
        "///attacker.example",
        "javascript:alert(1)",
        "data:text/html,test",
        r"/\attacker.example",
        "/\r\nLocation: https://attacker.example",
        "/path\x00value",
    ],
)
def test_unsafe_redirects_are_rejected(
        target,
):
    assert _is_safe_url(target) is False


# ==================================================
# FLASK-LOGIN USER LOADING
# ==================================================

def test_load_user_returns_valid_active_verified_user(
        app,
        user_factory,
):
    from flask import session

    user = make_auth_user(
        user_factory,
    )

    with app.test_request_context():
        session["_password_hash_fingerprint"] = (
            password_hash_fingerprint(user.password_hash)
        )

        loaded_user = load_user(
            str(user.id),
        )

    assert loaded_user is user


@pytest.mark.parametrize(
    "user_id",
    [
        None,
        "",
        "invalid",
        "not-a-number",
        "1.5",
    ],
)
def test_load_user_rejects_invalid_user_ids(
        app,
        user_id,
):
    with app.test_request_context():
        assert load_user(user_id) is None


def test_load_user_rejects_nonexistent_user(
        app,
):
    with app.test_request_context():
        assert load_user("999999") is None


def test_load_user_rejects_unverified_email(
        app,
        user_factory,
):
    from flask import session

    user = make_auth_user(
        user_factory,
        verified=False,
    )

    with app.test_request_context():
        session["_password_hash_fingerprint"] = (
            password_hash_fingerprint(user.password_hash)
        )

        assert load_user(str(user.id)) is None


@pytest.mark.parametrize(
    "account_state",
    [
        "inactive",
        "deleted",
        "anonymized",
    ],
)
def test_load_user_rejects_ineligible_accounts(
        app,
        user_factory,
        account_state,
):
    from flask import session

    user = make_auth_user(
        user_factory,
    )

    now = datetime.now(timezone.utc)

    if account_state == "inactive":
        user.is_active = False

    elif account_state == "deleted":
        user.deleted_at = now + timedelta(days=1)

    elif account_state == "anonymized":
        user.deleted_at = now + timedelta(days=1)

        user.anonymized_at = now + timedelta(days=2)

    with app.test_request_context():

        session["_password_hash_fingerprint"] = (
            password_hash_fingerprint(user.password_hash)
        )

        assert load_user(str(user.id)) is None


@pytest.mark.parametrize(
    "stored_fingerprint",
    [
        None,
        "",
        "incorrect-fingerprint",
        "0" * 64,
    ],
)
def test_load_user_rejects_invalid_session_fingerprint(
        app,
        user_factory,
        stored_fingerprint,
):
    from flask import session

    user = make_auth_user(
        user_factory,
    )

    with app.test_request_context():
        if stored_fingerprint is not None:
            session["_password_hash_fingerprint"] = (
                stored_fingerprint
            )

        assert load_user(str(user.id)) is None


# ==================================================
# LOGIN VERIFICATION REQUIREMENTS
# ==================================================

def test_unverified_user_cannot_establish_authenticated_session(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        verified=False,
    )

    response = client.post(
        "/login",
        data={
            "email": user.email,
            "phone_number": "",
            "password": TEST_PASSWORD,
            "submit": "Submit",
        },
    )

    assert response.status_code == 303

    assert response.location.endswith(
        "/verification-pending"
    )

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


def test_inactive_user_cannot_log_in(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
        is_active=False,
    )

    response = client.post(
        "/login",
        data={
            "email": user.email,
            "phone_number": "",
            "password": TEST_PASSWORD,
            "submit": "Submit",
        },
    )

    assert response.status_code == 200

    assert (
            b"Invalid email/phone number or password."
            in response.data
    )

    with client.session_transaction() as browser_session:
        assert "_user_id" not in browser_session


def test_login_rejects_deleted_account(
        client,
        user_factory,
):
    user = make_auth_user(
        user_factory,
    )

    user.deleted_at = datetime.now(
        timezone.utc,
    ) + timedelta(days=1)

    db.session.commit()

    response = client.post(
        "/login",
        data={
            "email": user.email,
            "phone_number": "",
            "password": TEST_PASSWORD,
            "submit": "Submit",
        },
    )

    assert response.status_code == 200

    assert (
            b"Invalid email/phone number or password."
            in response.data
    )

    with client.session_transaction() as browser_session:
        assert "_user_id" not in browser_session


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
