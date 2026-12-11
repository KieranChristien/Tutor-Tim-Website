import hashlib
import hmac

from flask import current_app, request
from flask_login import current_user
from flask_limiter.util import get_remote_address


def _identifier() -> tuple[str, str]:
    """Get the normalised submitted login identifier."""

    email = (
        request.form.get("email", "")
        .strip()
        .lower()
    )

    phone_number = (
        request.form.get("phone_number", "")
        .strip()
    )

    if bool(email) == bool(phone_number):
        return "invalid", ""

    if email:
        return "email", email

    return "phone", phone_number


def identifier_fingerprint() -> str:
    """
    Produce an HMAC fingerprint of the submitted identifier.

    This avoids storing raw email addresses or phone numbers
    in rate-limit storage.
    """

    identifier_type, identifier = _identifier()

    secret = current_app.config[
        "RATELIMIT_HMAC_KEY"
    ].encode("utf-8")

    message = (
        f"{identifier_type}:{identifier}"
    ).encode("utf-8")

    return hmac.new(
        secret,
        message,
        hashlib.sha256,
    ).hexdigest()


def login_pair_key() -> str:
    """
    Rate-limit a particular login identifier from
    a particular IP address.
    """

    ip_address = get_remote_address() or "unknown"

    return (
        f"login:{ip_address}:"
        f"{identifier_fingerprint()}"
    )


def authenticated_user_key() -> str:
    """
    Rate-limit operations by authenticated user.

    Falls back to IP for unauthenticated requests.
    """

    if current_user.is_authenticated:
        return f"user:{current_user.id}"

    return f"ip:{get_remote_address()}"


from flask import session


def pending_verification_key() -> str:
    """Identify the limited verification-pending session."""

    user_id = session.get(
        "pending_verification_user_id",
    )

    if isinstance(user_id, int) and not isinstance(user_id, bool):
        return f"pending-verification:user:{user_id}"

    return f"pending-verification:ip:{get_remote_address()}"
