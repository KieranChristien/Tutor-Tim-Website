from flask import session
from flask_login import login_user

import pytest

from web.security.rate_limits import (
    authenticated_user_key,
    identifier_fingerprint,
    login_pair_key,
    pending_verification_key,
)


# ==================================================
# TEST HELPERS
# ==================================================

def get_identifier_fingerprint(
        app,
        *,
        data,
        ip_address="198.51.100.10",
):
    """
    Generate a fingerprint inside a simulated login request.
    """

    with app.test_request_context(
            "/login",
            method="POST",
            data=data,
            environ_overrides={
                "REMOTE_ADDR": ip_address,
            },
    ):
        return identifier_fingerprint()


# ==================================================
# IDENTIFIER FINGERPRINTS
# ==================================================

def test_email_fingerprint_normalises_case_and_whitespace(
        app,
):
    first = get_identifier_fingerprint(
        app,
        data={
            "email": " Student@Example.com ",
            "phone_number": "",
        },
    )

    second = get_identifier_fingerprint(
        app,
        data={
            "email": "student@example.com",
            "phone_number": "",
        },
    )

    assert first == second


def test_email_fingerprint_does_not_expose_email_address(
        app,
):
    email = "student@example.com"

    fingerprint = get_identifier_fingerprint(
        app,
        data={
            "email": email,
            "phone_number": "",
        },
    )

    assert email not in fingerprint

    assert len(fingerprint) == 64


def test_email_and_phone_generate_different_fingerprints(
        app,
):
    email_fingerprint = get_identifier_fingerprint(
        app,
        data={
            "email": "+27821234567",
            "phone_number": "",
        },
    )

    phone_fingerprint = get_identifier_fingerprint(
        app,
        data={
            "email": "",
            "phone_number": "+27821234567",
        },
    )

    assert email_fingerprint != phone_fingerprint


def test_different_email_addresses_generate_different_fingerprints(
        app,
):
    first = get_identifier_fingerprint(
        app,
        data={
            "email": "first@example.com",
            "phone_number": "",
        },
    )

    second = get_identifier_fingerprint(
        app,
        data={
            "email": "second@example.com",
            "phone_number": "",
        },
    )

    assert first != second


# ==================================================
# LOGIN RATE-LIMIT KEYS
# ==================================================

def test_login_pair_key_contains_ip_and_fingerprint(
        app,
):
    ip_address = "198.51.100.20"

    with app.test_request_context(
            "/login",
            method="POST",
            data={
                "email": "student@example.com",
                "phone_number": "",
            },
            environ_overrides={
                "REMOTE_ADDR": ip_address,
            },
    ):
        key = login_pair_key()

        fingerprint = identifier_fingerprint()

    assert key.startswith(
        f"login:{ip_address}:"
    )

    assert fingerprint in key

    assert "student@example.com" not in key


def test_login_pair_key_changes_for_different_ip_addresses(
        app,
):
    data = {
        "email": "student@example.com",
        "phone_number": "",
    }

    with app.test_request_context(
            "/login",
            method="POST",
            data=data,
            environ_overrides={
                "REMOTE_ADDR": "198.51.100.21",
            },
    ):
        first = login_pair_key()

    with app.test_request_context(
            "/login",
            method="POST",
            data=data,
            environ_overrides={
                "REMOTE_ADDR": "198.51.100.22",
            },
    ):
        second = login_pair_key()

    assert first != second


# ==================================================
# AUTHENTICATED USER RATE-LIMIT KEYS
# ==================================================

def test_authenticated_user_key_uses_ip_when_unauthenticated(
        app,
):
    ip_address = "198.51.100.30"

    with app.test_request_context(
            "/",
            environ_overrides={
                "REMOTE_ADDR": ip_address,
            },
    ):
        key = authenticated_user_key()

    assert key == f"ip:{ip_address}"


def test_authenticated_user_key_uses_user_id_when_authenticated(
        app,
        user_factory,
):
    user = user_factory()

    with app.test_request_context("/"):
        assert login_user(user) is True

        key = authenticated_user_key()

    assert key == f"user:{user.id}"


# ==================================================
# PENDING VERIFICATION RATE-LIMIT KEYS
# ==================================================

def test_pending_verification_key_uses_ip_without_pending_session(
        app,
):
    ip_address = "198.51.100.40"

    with app.test_request_context(
            "/",
            environ_overrides={
                "REMOTE_ADDR": ip_address,
            },
    ):
        assert pending_verification_key() == (
            f"pending-verification:ip:{ip_address}"
        )


def test_pending_verification_key_uses_user_id(
        app,
):
    with app.test_request_context(
            "/",
            environ_overrides={
                "REMOTE_ADDR": "198.51.100.41",
            },
    ):
        session["pending_verification_user_id"] = 42

        assert pending_verification_key() == (
            "pending-verification:user:42"
        )


@pytest.mark.parametrize(
    "invalid_user_id",
    [
        None,
        "",
        "42",
        True,
        False,
        0.5,
    ],
)
def test_pending_verification_key_rejects_invalid_session_user_ids(
        app,
        invalid_user_id,
):
    ip_address = "198.51.100.42"

    with app.test_request_context(
            "/",
            environ_overrides={
                "REMOTE_ADDR": ip_address,
            },
    ):
        if invalid_user_id is not None:
            session["pending_verification_user_id"] = (
                invalid_user_id
            )

        assert pending_verification_key() == (
            f"pending-verification:ip:{ip_address}"
        )
