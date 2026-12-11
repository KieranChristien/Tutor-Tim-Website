import hashlib
from datetime import datetime, timedelta, timezone

from tests.support.authentication import login, login_as
from tests.support.users import TEST_PASSWORD, make_verified_user
from web import db
from web.models.auth import AuthTokenPurpose, AuthToken
from web.services.auth_tokens import issue_auth_token
from web.models.notification import AuthNotificationTemplate, Notification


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
        ),
    ).all()

    by_template = {
        AuthNotificationTemplate(notification.template_key): notification
        for notification in notifications
    }

    assert (
            by_template[AuthNotificationTemplate.EMAIL_CHANGE_CONFIRMATION].recipient
            == "new-address@example.com"
    )

    assert (
            by_template[AuthNotificationTemplate.EMAIL_CHANGE_RECOVERY].recipient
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
                reset_token.encode("ascii"),
            ).hexdigest(),
        ),
    )

    assert token is not None
    assert token.revoked_at is not None


def test_email_recovery_get_does_not_consume_token(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
        email="original@example.com",
    )

    user.email = "new-address@example.com"

    db_session.flush()

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
        destination="original@example.com",
        expires_in=timedelta(hours=24),
    )

    db_session.commit()

    response = client.get(
        "/recover-email-change",
        query_string={"token": raw_token},
    )

    assert response.status_code == 200

    db_session.refresh(user)

    assert user.email == "new-address@example.com"

    token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.token_hash == hashlib.sha256(
                raw_token.encode("ascii"),
            ).hexdigest(),
        ),
    )

    assert token is not None
    assert token.used_at is None


def test_email_recovery_invalidates_session_and_requires_password_reset(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
        email="original@example.com",
    )

    # Simulate that the email change was already completed.
    user.email = "new-address@example.com"

    db_session.flush()

    # Establish a session that should be invalidated.
    login_as(client, user)

    old_session_version = user.session_version

    recovery_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
        destination="original@example.com",
        expires_in=timedelta(hours=24),
    )

    db_session.commit()

    response = client.post(
        "/recover-email-change",
        data={
            "token": recovery_token,
            "submit": "Recover my account",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.location.endswith("/login")

    db_session.refresh(user)

    assert user.email == "original@example.com"

    assert user.email_verified_at is not None

    assert user.password_reset_required_at is not None

    assert user.session_version == old_session_version + 1

    # The current browser session must also be cleared.
    with client.session_transaction() as browser_session:
        assert "_user_id" not in browser_session
        assert "_session_version" not in browser_session

    # A password-reset email must be queued to the restored address.
    notification = db_session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key == AuthNotificationTemplate.PASSWORD_RESET.value,
        ),
    )

    assert notification is not None

    assert notification.recipient == "original@example.com"


def test_email_recovery_rejects_expired_token(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
        email="original@example.com",
    )

    user.email = "new-address@example.com"

    db_session.flush()

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
        destination="original@example.com",
        expires_in=timedelta(hours=24),
    )

    token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.token_hash == hashlib.sha256(
                raw_token.encode("ascii"),
            ).hexdigest(),
        ),
    )

    now = datetime.now(timezone.utc)

    token.created_at = now - timedelta(days=2)
    token.expires_at = now - timedelta(minutes=1)

    db_session.commit()

    response = client.get(
        "/recover-email-change",
        query_string={"token": raw_token},
    )

    assert response.status_code == 400

    db_session.refresh(user)

    assert user.email == "new-address@example.com"
