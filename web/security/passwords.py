import hashlib
import hmac
import secrets

from flask import current_app
from werkzeug.security import (
    check_password_hash,
    generate_password_hash,
)

PASSWORD_HASH_METHOD = "scrypt:32768:8:1"

_DUMMY_PASSWORD_HASH = generate_password_hash(
    secrets.token_urlsafe(32),
    method=PASSWORD_HASH_METHOD,
)


def hash_password(password: str) -> str:
    """Generate a secure password hash."""

    return generate_password_hash(
        password,
        method=PASSWORD_HASH_METHOD,
    )


def verify_password_hash(
        password_hash: str | None,
        password: str,
) -> bool:
    """
    Verify a password.

    If no real password hash is available, perform the
    same expensive operation using a dummy hash.
    """

    if password_hash is None:
        check_password_hash(
            _DUMMY_PASSWORD_HASH,
            password,
        )

        return False

    return check_password_hash(
        password_hash,
        password,
    )


def password_hash_fingerprint(password_hash: str) -> str:
    """
    Generate a session fingerprint tied to the user's
    current password hash.

    Changing the password automatically invalidates
    every existing session.
    """

    secret = current_app.config["SECRET_KEY"].encode("utf-8")

    return hmac.new(
        secret,
        password_hash.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
