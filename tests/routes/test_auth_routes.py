from datetime import datetime, timezone

from sqlalchemy import select

from web import db
from web.models.audit_log import AuditLog
from web.security.passwords import hash_password


# ==================================================
# TEST HELPERS
# ==================================================

def make_verified_user(
    user_factory,
    *,
    email="auth-flow@example.com",
):
    """
    Create a student with a valid password and verified email.
    """

    user = user_factory(
        email=email,
    )

    user.password_hash = hash_password(
        "CorrectHorseBatteryStaple123"
    )

    user.email_verified_at = datetime.now(
        timezone.utc
    )

    db.session.flush()

    return user


def login(
    client,
    user,
    *,
    next_url=None,
):
    """
    Submit the production login form for a test user.
    """

    query_string = (
        {"next": next_url}
        if next_url is not None
        else None
    )

    return client.post(
        "/login",
        query_string=query_string,
        data={
            "email": user.email,
            "phone_number": "",
            "password": "CorrectHorseBatteryStaple123",
            "submit": "Submit",
        },
        follow_redirects=False,
    )


# ==================================================
# LOGIN TESTS
# ==================================================

def test_login_establishes_fresh_session_and_records_audit(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
    )

    response = login(
        client,
        user,
        next_url="/privacy",
    )

    assert response.status_code == 303

    assert response.location.endswith("/privacy")

    db_session.refresh(user)

    assert user.last_login_at is not None

    event = db_session.scalar(
        select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.login.succeeded",
        )
    )

    assert event is not None

    with client.session_transaction() as browser_session:

        assert browser_session.get("_user_id") == str(user.id)

        assert browser_session.get("_fresh") is True

        assert browser_session.get(
            "_password_hash_fingerprint"
        )


def test_login_rejects_external_next_redirect(
    client,
    user_factory,
):
    user = make_verified_user(
        user_factory,
    )

    response = login(
        client,
        user,
        next_url="https://attacker.example",
    )

    assert response.status_code == 303

    assert response.location == "/"


def test_failed_login_uses_generic_message_and_records_anonymous_audit(
    client,
    db_session,
):
    response = client.post(
        "/login",
        data={
            "email": "unknown-user@example.com",
            "phone_number": "",
            "password": "IncorrectPassword123",
            "submit": "Submit",
        },
    )

    assert response.status_code == 200

    assert (
        b"Invalid email/phone number or password."
        in response.data
    )

    event = db_session.scalar(
        select(AuditLog).where(
            AuditLog.action == "auth.login.failed",
            AuditLog.actor_user_id.is_(None),
        )
    )

    assert event is not None

    assert event.entity_type == "login_identifier"

    with client.session_transaction() as browser_session:
        assert "_user_id" not in browser_session


# ==================================================
# REAUTHENTICATION TESTS
# ==================================================

def test_reauthentication_requires_correct_password_and_refreshes_session(
    client,
    user_factory,
):
    user = make_verified_user(
        user_factory,
    )

    login_response = login(
        client,
        user,
    )

    assert login_response.status_code == 303

    # Simulate an authenticated but non-fresh session.
    with client.session_transaction() as browser_session:
        browser_session["_fresh"] = False

    # First attempt: incorrect password.
    failed = client.post(
        "/reauthenticate?next=/privacy",
        data={
            "password": "WrongPassword123",
            "submit": "Submit",
        },
    )

    assert failed.status_code == 200

    assert (
        b"Incorrect password. Please try again."
        in failed.data
    )

    with client.session_transaction() as browser_session:
        assert browser_session.get("_fresh") is False

    # Second attempt: correct password.
    succeeded = client.post(
        "/reauthenticate?next=/privacy",
        data={
            "password": "CorrectHorseBatteryStaple123",
            "submit": "Submit",
        },
    )

    assert succeeded.status_code == 303

    assert succeeded.location.endswith("/privacy")

    with client.session_transaction() as browser_session:
        assert browser_session.get("_fresh") is True


# ==================================================
# LOGOUT TESTS
# ==================================================

def test_logout_clears_session_and_records_audit(
    client,
    user_factory,
    db_session,
):
    user = make_verified_user(
        user_factory,
    )

    assert login(
        client,
        user,
    ).status_code == 303

    response = client.post(
        "/logout",
    )

    assert response.status_code == 303

    assert response.location == "/"

    with client.session_transaction() as browser_session:

        assert "_user_id" not in browser_session

        assert "_password_hash_fingerprint" not in browser_session

    event = db_session.scalar(
        select(AuditLog).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "auth.logout.succeeded",
        )
    )

    assert event is not None


def test_logout_does_not_succeed_when_audit_commit_fails(
    client,
    user_factory,
    monkeypatch,
):
    user = make_verified_user(
        user_factory,
    )

    assert login(
        client,
        user,
    ).status_code == 303

    # Simulate the database transaction helper reporting failure.
    monkeypatch.setattr(
        "web.routes.auth.commit_session",
        lambda **_kwargs: False,
    )

    response = client.post(
        "/logout",
    )

    assert response.status_code == 500

    # The session must remain intact because logout did not complete.
    with client.session_transaction() as browser_session:

        assert browser_session.get("_user_id") == str(user.id)