import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from tests.support.authentication import login_as
from tests.support.users import make_verified_user

from web.config.extensions import db
from web.models.audit_log import AuditLog
from web.models.auth import AuthToken, AuthTokenPurpose
from web.services.auth.tokens import issue_auth_token


def issue_email_change_token(
    user,
    destination,
    *,
    lifetime=timedelta(minutes=30),
):
    return issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.CHANGE_EMAIL,
        destination=destination,
        expires_in=lifetime,
    )


def get_token(raw_token):
    return db.session.scalar(
        db.select(AuthToken).where(
            AuthToken.token_hash == hashlib.sha256(
                raw_token.encode("ascii"),
            ).hexdigest(),
        ),
    )


def submit_email_confirmation(client, raw_token):
    return client.post(
        "/confirm-email-change",
        data={
            "token": raw_token,
            "submit": "Confirm",
        },
        follow_redirects=False,
    )


def test_email_confirmation_get_does_not_consume_token(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(user_factory)

    raw_token = issue_email_change_token(
        user,
        "new-address@example.com",
    )

    db_session.commit()

    response = client.get(
        "/confirm-email-change",
        query_string={"token": raw_token},
    )

    assert response.status_code == 200

    token = get_token(raw_token)

    assert token is not None
    assert token.used_at is None
    assert user.email != "new-address@example.com"


def test_email_confirmation_updates_email_and_verification(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
        email="original@example.com",
    )

    original_session_version = user.session_version

    login_as(client, user)

    raw_token = issue_email_change_token(
        user,
        "new-address@example.com",
    )

    db_session.commit()

    response = submit_email_confirmation(
        client,
        raw_token,
    )

    assert response.status_code == 303
    assert response.location.endswith("/login")

    db_session.refresh(user)

    assert user.email == "new-address@example.com"
    assert user.email_verified_at is not None

    assert user.session_version == original_session_version + 1

    token = get_token(raw_token)

    assert token is not None
    assert token.used_at is not None

    audit_event = db_session.scalar(
        db.select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.email_change.succeeded",
        ),
    )

    assert audit_event is not None

    # The previous authenticated session must no longer work.
    protected_response = client.get("/student/account")

    assert protected_response.status_code == 302


def test_email_confirmation_token_cannot_be_reused(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
        email="original@example.com",
    )

    raw_token = issue_email_change_token(
        user,
        "new-address@example.com",
    )

    db_session.commit()

    first_response = submit_email_confirmation(
        client,
        raw_token,
    )

    assert first_response.status_code == 303

    second_response = submit_email_confirmation(
        client,
        raw_token,
    )

    assert second_response.status_code == 400

    db_session.refresh(user)

    assert user.email == "new-address@example.com"


def test_email_confirmation_rejects_expired_token(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(user_factory)

    raw_token = issue_email_change_token(
        user,
        "new-address@example.com",
    )

    token = get_token(raw_token)

    now = datetime.now(timezone.utc)

    # Maintain the database expiry chronology constraint.
    token.created_at = now - timedelta(hours=1)
    token.expires_at = now - timedelta(minutes=1)

    db_session.commit()

    response = client.get(
        "/confirm-email-change",
        query_string={"token": raw_token},
    )

    assert response.status_code == 400

    db_session.refresh(user)

    assert user.email != "new-address@example.com"


def test_email_confirmation_rejects_wrong_token_purpose(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(user_factory)

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
        destination=user.email,
        expires_in=timedelta(minutes=30),
    )

    db_session.commit()

    response = client.get(
        "/confirm-email-change",
        query_string={"token": raw_token},
    )

    assert response.status_code == 400


def test_email_confirmation_rejects_address_owned_by_another_user(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
        email="original@example.com",
    )

    other_user = make_verified_user(
        user_factory,
        email="already-owned@example.com",
    )

    raw_token = issue_email_change_token(
        user,
        other_user.email,
    )

    db_session.commit()

    response = submit_email_confirmation(
        client,
        raw_token,
    )

    assert response.status_code == 400

    db_session.refresh(user)
    db_session.refresh(other_user)

    assert user.email == "original@example.com"
    assert other_user.email == "already-owned@example.com"

    # The failed operation must not consume the token.
    token = get_token(raw_token)

    assert token.used_at is None


def test_email_confirmation_rejects_address_claimed_after_request(
    client,
    user_factory,
    db_session,
):
    original_email = "original@example.com"
    proposed_email = "new-address@example.com"

    user = make_verified_user(
        user_factory,
        email=original_email,
    )

    raw_token = issue_email_change_token(
        user,
        proposed_email,
    )

    db_session.commit()

    # Another account acquires the proposed address.
    other_user = make_verified_user(
        user_factory,
        email=proposed_email,
    )

    db_session.commit()

    response = submit_email_confirmation(
        client,
        raw_token,
    )

    assert response.status_code == 400

    db_session.refresh(user)
    db_session.refresh(other_user)

    assert user.email == original_email
    assert other_user.email == proposed_email

    # The failed transaction must not consume the token.
    token = get_token(raw_token)

    assert token is not None
    assert token.used_at is None


@pytest.mark.parametrize(
    "endpoint",
    [
        "/confirm-email-change",
        "/recover-email-change",
    ],
)
def test_invalid_email_change_links_are_not_cached(
    client,
    endpoint,
):
    response = client.get(
        endpoint,
        query_string={
            "token": "not-a-real-token",
        },
    )

    assert response.status_code == 400

    assert response.headers["Cache-Control"] == "no-store"

    assert response.headers["Referrer-Policy"] == "no-referrer"
