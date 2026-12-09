from datetime import datetime, timedelta, timezone

from tests.support.authentication import TEST_PASSWORD, make_auth_user
from web import db
from web.models.auth import AuthTokenPurpose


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
