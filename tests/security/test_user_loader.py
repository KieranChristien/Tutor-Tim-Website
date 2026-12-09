from datetime import datetime, timedelta, timezone

import pytest

from tests.support.authentication import make_auth_user
from web.routes.auth import load_user
from web.security.passwords import password_hash_fingerprint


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
