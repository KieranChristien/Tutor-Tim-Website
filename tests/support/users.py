"""Shared user helpers for tests."""
from datetime import datetime, timezone

from web import db
from web.security.passwords import hash_password

TEST_PASSWORD = "CorrectHorseBatteryStaple123"


def make_auth_user(
        user_factory,
        *,
        email: str | None = None,
        password=TEST_PASSWORD,
        verified=True,
        is_active=True,
        **kwargs,
):
    """
    Create a test account with configurable authentication state.

    Additional keyword arguments are passed to user_factory.
    """

    user = user_factory(
        email=email,
        is_active=is_active,
        **kwargs,
    )

    if password is not None:
        user.password_hash = hash_password(password)

    if verified:
        user.email_verified_at = datetime.now(timezone.utc)

    db.session.flush()

    return user


def make_verified_user(
        user_factory,
        *,
        email: str | None = None,
        password=TEST_PASSWORD,
        is_active=True,
        **kwargs,
):
    """Create an account with a verified email address."""

    return make_auth_user(
        user_factory,
        email=email,
        password=password,
        verified=True,
        is_active=is_active,
        **kwargs,
    )
