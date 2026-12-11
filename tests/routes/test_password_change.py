from datetime import timedelta

from tests.support.authentication import login, login_as
from tests.support.users import TEST_PASSWORD, make_verified_user

from web.extensions import db
from web.models.audit_log import AuditLog
from web.models.auth import AuthTokenPurpose, AuthToken
from web.models.notification import AuthNotificationTemplate, Notification
from web.security.passwords import verify_password_hash
from web.services.auth_tokens import issue_auth_token

NEW_PASSWORD = "NewSecurePassword456"


def submit_password_change(
    client,
    *,
    current_password=TEST_PASSWORD,
    new_password=NEW_PASSWORD,
    confirmation=NEW_PASSWORD,
):
    return client.post(
        "/change-password",
        data={
            "current_password": current_password,
            "new_password": new_password,
            "confirm_password": confirmation,
            "submit": "Change password",
        },
        follow_redirects=False,
    )


def test_password_change_requires_fresh_session(
    client,
    user_factory,
):
    user = make_verified_user(user_factory)

    login(client, user)

    with client.session_transaction() as browser_session:
        browser_session["_fresh"] = False

    response = client.get("/change-password")

    assert response.status_code == 302
    assert "/reauthenticate" in response.location


def test_password_change_rejects_incorrect_current_password(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(user_factory)

    original_hash = user.password_hash

    login(client, user)

    response = submit_password_change(
        client,
        current_password="IncorrectPassword123",
    )

    assert response.status_code == 200

    db_session.refresh(user)

    assert user.password_hash == original_hash

    notification = db_session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key ==
            AuthNotificationTemplate.PASSWORD_CHANGE_ALERT.value,
        ),
    )

    assert notification is None

    recovery_token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.RESET_PASSWORD,
        ),
    )

    assert recovery_token is None

    audit_event = db_session.scalar(
        db.select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.password_change.failed",
        ),
    )

    assert audit_event is not None


def test_password_change_rejects_mismatched_password_confirmation(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(user_factory)

    original_hash = user.password_hash

    login(client, user)

    response = submit_password_change(
        client,
        confirmation="DifferentPassword789",
    )

    assert response.status_code == 200

    db_session.refresh(user)

    assert user.password_hash == original_hash

    notification = db_session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key ==
            AuthNotificationTemplate.PASSWORD_CHANGE_ALERT.value,
        ),
    )

    assert notification is None

    recovery_token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.RESET_PASSWORD,
        ),
    )

    assert recovery_token is None


def test_successful_password_change_queues_security_notification(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(user_factory)

    login(client, user)

    original_session_version = user.session_version

    response = submit_password_change(client)

    assert response.status_code == 303

    db_session.refresh(user)

    assert verify_password_hash(
        user.password_hash,
        NEW_PASSWORD,
    )

    assert user.session_version == original_session_version + 1

    notification = db_session.scalar(
        db.select(Notification).where(
            Notification.user_id == user.id,
            Notification.template_key ==
            AuthNotificationTemplate.PASSWORD_CHANGE_ALERT.value,
        ),
    )

    assert notification is not None

    assert notification.recipient == user.email

    assert notification.payload["changed_at"]

    assert notification.payload["purpose"] == (
        AuthTokenPurpose.RESET_PASSWORD.value
    )

    assert "encrypted_token" in notification.payload

    recovery_token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.RESET_PASSWORD,
        ),
    )

    assert recovery_token is not None

    assert recovery_token.destination == user.email

    assert recovery_token.used_at is None

    assert recovery_token.revoked_at is None

    assert recovery_token.expires_at > recovery_token.created_at

    assert (
            recovery_token.expires_at - recovery_token.created_at
            == timedelta(minutes=30)
    )

    audit_event = db_session.scalar(
        db.select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.password_change.succeeded",
        ),
    )

    assert audit_event is not None

    assert audit_event.metadata_["method"] == "authenticated_user"

    assert audit_event.metadata_["security_notification_queued"] is True

    # The current authenticated session remains valid.
    assert client.get("/student/account").status_code == 200


def test_password_change_invalidates_other_sessions_and_tokens(
    app,
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(user_factory)

    # Establish another authenticated session on another device.
    other_client = app.test_client()

    login_as(other_client, user)

    # Establish the session performing the password change.
    login(client, user)

    old_session_version = user.session_version

    issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.CHANGE_EMAIL,
        destination="new-address@example.com",
        expires_in=timedelta(minutes=30),
    )

    db_session.commit()

    response = submit_password_change(client)

    assert response.status_code == 303

    db_session.refresh(user)

    assert user.session_version == old_session_version + 1

    # The old session on another device must no longer work.
    other_response = other_client.get("/student/account")

    assert other_response.status_code == 302

    # The session that performed the password change remains valid.
    current_response = client.get("/student/account")

    assert current_response.status_code == 200

    # The outstanding email-change token must be revoked.
    token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.CHANGE_EMAIL,
        ),
    )

    assert token is not None
    assert token.revoked_at is not None
    assert token.used_at is None

    # The newly issued password-reset token must remain valid.
    recovery_token = db_session.scalar(
        db.select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == AuthTokenPurpose.RESET_PASSWORD,
        ),
    )

    assert recovery_token is not None

    assert recovery_token.destination == user.email

    assert recovery_token.revoked_at is None

    assert recovery_token.used_at is None
