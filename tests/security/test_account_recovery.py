import hashlib
from datetime import timedelta

from tests.support.authentication import login
from tests.support.users import TEST_PASSWORD, make_verified_user
from web import db
from web.models import Notification
from web.models.auth import AuthTokenPurpose, AuthToken
from web.services.auth_tokens import issue_auth_token


def test_email_change_rejects_incorrect_current_password(
        client,
        user_factory,
):
    user = make_verified_user(
        user_factory,
        email="auth-flow@example.com",
    )

    login(client, user)

    response = client.post(
        "/change-email",
        data={
            "current_password": "WrongPassword123",
            "email": "new-address@example.com",
            "submit": "Request email change",
        },
    )

    assert response.status_code == 200

    assert b"current password is incorrect" in response.data.lower()

    assert user.email == "auth-flow@example.com"


def test_email_change_requires_fresh_session(
        client,
        user_factory,
):
    user = make_verified_user(
        user_factory,
        email="auth-flow@example.com",
    )

    login(client, user)

    with client.session_transaction() as browser_session:
        browser_session["_fresh"] = False

    response = client.get("/change-email")

    assert response.status_code == 302

    assert "/reauthenticate" in response.location


def test_email_change_queues_new_and_original_address_notifications(
        client,
        user_factory,
        db_session,
):
    user = make_verified_user(
        user_factory,
        email="auth-flow@example.com",
    )

    login(client, user)

    response = client.post(
        "/change-email",
        data={
            "current_password": TEST_PASSWORD,
            "email": "new-address@example.com",
            "submit": "Request email change",
        },
    )

    assert response.status_code == 303

    notifications = db_session.scalars(
        db.select(Notification).where(
            Notification.user_id == user.id,
        )
    ).all()

    by_template = {
        notification.template_key: notification
        for notification in notifications
    }

    assert (
            by_template["auth.change_email"].recipient
            == "new-address@example.com"
    )

    assert (
            by_template["auth.email_change_recovery"].recipient
            == "auth-flow@example.com"
    )


def test_email_recovery_restores_original_address(
        client,
        user_factory,
        db_session,
):
    user = make_verified_user(
        user_factory,
        email="auth-flow@example.com",
    )

    user.email = "new-address@example.com"

    db_session.flush()

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
        destination="auth-flow@example.com",
        expires_in=timedelta(hours=24),
    )

    db_session.commit()

    response = client.post(
        "/recover-email-change",
        data={
            "token": raw_token,
            "submit": "Recover my account",
        },
    )

    assert response.status_code == 303

    db_session.refresh(user)

    assert user.email == "auth-flow@example.com"

    assert user.email_verified_at is not None

    assert user.password_reset_required_at is not None


def test_email_recovery_invalidates_outstanding_auth_tokens(
        client,
        user_factory,
        db_session,
):
    user = make_verified_user(
        user_factory,
        email="auth-flow@example.com",
    )

    recovery_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
        destination=user.email,
        expires_in=timedelta(hours=24),
    )

    reset_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
        destination=user.email,
        expires_in=timedelta(minutes=30),
    )

    # Use the appropriate token issuance ordering in the fixture:
    # only one outstanding token per user/purpose is permitted.

    db_session.commit()

    response = client.post(
        "/recover-email-change",
        data={
            "token": recovery_token,
            "submit": "Recover my account",
        },
    )

    assert response.status_code == 303

    db_session.refresh(user)

    assert user.password_reset_required_at is not None

    token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.token_hash == hashlib.sha256(
                reset_token.encode("ascii")
            ).hexdigest()
        )
    )

    assert token is not None
    assert token.revoked_at is not None
