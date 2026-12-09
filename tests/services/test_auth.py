from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from web.security.passwords import hash_password, verify_password_hash
from web.services.auth import (
    InvalidCredentialsError,
    UserAlreadyRegisteredError,
    UserLoginError,
    UserRegistrationError,
    authenticate_user,
    generate_auth_token,
    is_identifier_verified,
    register_user,
    verify_user_password,
)

TEST_PASSWORD = "CorrectHorseBatteryStaple123"
TEST_TIMEZONE = "Africa/Johannesburg"


# ==================================================
# AUTHENTICATION TOKEN GENERATION
# ==================================================

def test_generate_auth_token_returns_raw_token_and_sha256_hash():
    raw_token, token_hash = generate_auth_token()

    assert raw_token
    assert token_hash == hashlib.sha256(
        raw_token.encode("ascii")
    ).hexdigest()
    assert token_hash != raw_token


def test_generate_auth_token_returns_a_new_token_each_time():
    first_raw, first_hash = generate_auth_token()
    second_raw, second_hash = generate_auth_token()

    assert first_raw != second_raw
    assert first_hash != second_hash


# ==================================================
# IDENTIFIER VERIFICATION
# ==================================================

def test_is_identifier_verified_checks_email_verification(user_factory):
    user = user_factory()

    assert is_identifier_verified(
        user,
        email=user.email,
        phone_number=None,
    ) is False

    user.email_verified_at = datetime.now(timezone.utc)

    assert is_identifier_verified(
        user,
        email=user.email,
        phone_number=None,
    ) is True


def test_is_identifier_verified_checks_phone_verification(user_factory):
    user = user_factory(phone_number="+27821234567")

    assert is_identifier_verified(
        user,
        email=None,
        phone_number=user.phone_number,
    ) is False

    user.phone_verified_at = datetime.now(timezone.utc)

    assert is_identifier_verified(
        user,
        email=None,
        phone_number=user.phone_number,
    ) is True


def test_is_identifier_verified_returns_false_without_identifier(user_factory):
    user = user_factory()

    user.email_verified_at = datetime.now(timezone.utc)
    user.phone_verified_at = datetime.now(timezone.utc)

    assert is_identifier_verified(
        user,
        email=None,
        phone_number=None,
    ) is False


# ==================================================
# PASSWORD AND ACCOUNT ELIGIBILITY
# ==================================================

def test_verify_user_password_accepts_correct_password(user_factory):
    user = user_factory()
    user.password_hash = hash_password(TEST_PASSWORD)

    assert verify_user_password(user, TEST_PASSWORD) is True
    assert verify_user_password(user, "WrongPassword123") is False


def test_verify_user_password_rejects_missing_user():
    assert verify_user_password(None, TEST_PASSWORD) is False


@pytest.mark.parametrize(
    "account_state",
    ["inactive", "deleted", "anonymized"],
)
def test_verify_user_password_rejects_ineligible_account(
        user_factory,
        account_state,
):
    user = user_factory()
    user.password_hash = hash_password(TEST_PASSWORD)

    future = datetime.now(timezone.utc) + timedelta(days=1)

    if account_state == "inactive":
        user.is_active = False

    elif account_state == "deleted":
        user.deleted_at = future

    elif account_state == "anonymized":
        user.deleted_at = future
        user.anonymized_at = future + timedelta(seconds=1)

    assert verify_user_password(user, TEST_PASSWORD) is False


# ==================================================
# USER REGISTRATION
# ==================================================

def test_register_user_normalises_email_and_hashes_password():
    user = register_user(
        name="Test Student",
        email="  STUDENT@EXAMPLE.TEST  ",
        phone_number=None,
        password=TEST_PASSWORD,
        timezone=TEST_TIMEZONE,
    )

    assert user.email == "student@example.test"
    assert user.phone_number is None
    assert user.name == "Test Student"
    assert user.timezone == TEST_TIMEZONE

    assert user.password_hash != TEST_PASSWORD
    assert verify_password_hash(
        user.password_hash,
        TEST_PASSWORD,
    ) is True


def test_register_user_strips_phone_number():
    user = register_user(
        name="Phone Student",
        email=None,
        phone_number="  +27821234567  ",
        password=TEST_PASSWORD,
        timezone=TEST_TIMEZONE,
    )

    assert user.email is None
    assert user.phone_number == "+27821234567"


def test_register_user_rejects_missing_identifier():
    with pytest.raises(UserRegistrationError, match="exactly one"):
        register_user(
            name="No Identifier",
            email=None,
            phone_number=None,
            password=TEST_PASSWORD,
            timezone=TEST_TIMEZONE,
        )


def test_register_user_rejects_both_identifiers():
    with pytest.raises(UserRegistrationError, match="exactly one"):
        register_user(
            name="Two Identifiers",
            email="student@example.test",
            phone_number="+27821234567",
            password=TEST_PASSWORD,
            timezone=TEST_TIMEZONE,
        )


def test_register_user_rejects_duplicate_email(user_factory):
    user_factory(email="existing@example.test")

    with pytest.raises(
            UserAlreadyRegisteredError,
            match="Email address",
    ):
        register_user(
            name="Duplicate Email",
            email=" EXISTING@EXAMPLE.TEST ",
            phone_number=None,
            password=TEST_PASSWORD,
            timezone=TEST_TIMEZONE,
        )


def test_register_user_rejects_duplicate_phone_number(user_factory):
    user_factory(phone_number="+27821234567")

    with pytest.raises(
            UserAlreadyRegisteredError,
            match="Phone number",
    ):
        register_user(
            name="Duplicate Phone",
            email=None,
            phone_number="+27821234567",
            password=TEST_PASSWORD,
            timezone=TEST_TIMEZONE,
        )


# ==================================================
# USER AUTHENTICATION
# ==================================================

def test_authenticate_user_accepts_normalised_email(user_factory):
    user = user_factory(email="student@example.test")
    user.password_hash = hash_password(TEST_PASSWORD)

    authenticated = authenticate_user(
        email="  STUDENT@EXAMPLE.TEST ",
        phone_number=None,
        password=TEST_PASSWORD,
    )

    assert authenticated.id == user.id


def test_authenticate_user_accepts_phone_number(user_factory):
    user = user_factory(phone_number="+27821234567")
    user.password_hash = hash_password(TEST_PASSWORD)

    authenticated = authenticate_user(
        email=None,
        phone_number="  +27821234567  ",
        password=TEST_PASSWORD,
    )

    assert authenticated.id == user.id


def test_authenticate_user_rejects_missing_identifier():
    with pytest.raises(UserLoginError, match="exactly one"):
        authenticate_user(
            email=None,
            phone_number=None,
            password=TEST_PASSWORD,
        )


def test_authenticate_user_rejects_both_identifiers():
    with pytest.raises(UserLoginError, match="exactly one"):
        authenticate_user(
            email="student@example.test",
            phone_number="+27821234567",
            password=TEST_PASSWORD,
        )


def test_authenticate_user_uses_generic_error_for_unknown_account():
    with pytest.raises(
            InvalidCredentialsError,
            match="Invalid email/phone number or password",
    ):
        authenticate_user(
            email="unknown@example.test",
            phone_number=None,
            password=TEST_PASSWORD,
        )


def test_authenticate_user_rejects_incorrect_password(user_factory):
    user = user_factory(email="student@example.test")
    user.password_hash = hash_password(TEST_PASSWORD)

    with pytest.raises(
            InvalidCredentialsError,
            match="Invalid email/phone number or password",
    ):
        authenticate_user(
            email=user.email,
            phone_number=None,
            password="IncorrectPassword123",
        )


def test_authenticate_user_rejects_inactive_account(user_factory):
    user = user_factory(
        email="inactive@example.test",
        is_active=False,
    )
    user.password_hash = hash_password(TEST_PASSWORD)

    with pytest.raises(
            InvalidCredentialsError,
            match="Invalid email/phone number or password",
    ):
        authenticate_user(
            email=user.email,
            phone_number=None,
            password=TEST_PASSWORD,
        )
