import secrets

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