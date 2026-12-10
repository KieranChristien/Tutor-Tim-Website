from sqlalchemy import select, update

from tests.support.authentication import login
from tests.support.users import TEST_PASSWORD, make_verified_user
from web.models import User
from web.models.audit_log import AuditLog


# ==================================================
# LOGIN TESTS
# ==================================================

def test_login_establishes_fresh_session_and_records_audit(
        client,
        user_factory,
        db_session,
):
    user = make_verified_user(user_factory)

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
    user = make_verified_user(user_factory)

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
    user = make_verified_user(user_factory)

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
            "password": TEST_PASSWORD,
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
    user = make_verified_user(user_factory)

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
    user = make_verified_user(user_factory)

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


def test_session_version_change_invalidates_existing_session(
        client,
        user_factory,
        db_session,
):
    user = make_verified_user(user_factory)

    response = login(client, user)
    assert response.status_code == 303

    original_version = user.session_version

    # Confirm the browser has the original version.
    with client.session_transaction() as browser_session:
        assert (
                browser_session["_session_version"]
                == original_version
        )

    # Simulate a security event in another session.
    db_session.execute(
        update(User)
        .where(User.id == user.id)
        .values(
            session_version=User.session_version + 1
        )
    )

    db_session.commit()

    # Ensure subsequent ORM reads retrieve the database value.
    db_session.expire_all()

    updated_version = db_session.scalar(
        select(User.session_version).where(
            User.id == user.id
        )
    )

    assert updated_version == original_version + 1

    # The browser must still hold the old version.
    with client.session_transaction() as browser_session:
        assert (
                browser_session["_session_version"]
                == original_version
        )

    # The old authenticated session must no longer work.
    response = client.get("/student/account")

    assert response.status_code == 302
