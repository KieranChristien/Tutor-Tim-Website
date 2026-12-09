"""Shared authentication helpers for tests."""

from datetime import datetime, timezone

from web import db
from web.security.passwords import hash_password


# --------------------------------------------------
# Test helpers
# --------------------------------------------------

def login_as(client, user, *, fresh=True):
    """Authenticate a test user."""

    response = client.post(
        f"/_test/login/{user.id}",
        query_string={"fresh": str(fresh).lower()},
    )

    assert response.status_code == 204


TEST_PASSWORD = "CorrectHorseBatteryStaple123"


def make_auth_user(
        user_factory,
        *,
        email="security@example.com",
        verified=True,
        is_active=True,
):
    """Create an account with a real password hash."""

    user = user_factory(
        email=email,
        is_active=is_active,
    )

    user.password_hash = hash_password(
        TEST_PASSWORD,
    )

    if verified:
        user.email_verified_at = datetime.now(
            timezone.utc,
        )

    db.session.flush()

    return user
