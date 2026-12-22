import hashlib
import secrets

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update

from web.config.extensions import db
from web.models.auth import AuthToken, AuthTokenPurpose
from web.models.user import User


class InvalidAuthTokenError(Exception):
    """The supplied authentication token is invalid."""


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(
        raw_token.encode("ascii"),
    ).hexdigest()


def issue_auth_token(
    *,
    user: User,
    purpose: AuthTokenPurpose,
    destination: str | None,
    expires_in: timedelta,
) -> str:
    """
    Create a new single-use authentication token.

    The raw token is returned once and must only be delivered
    to the intended destination. Only its hash is persisted.
    """

    if expires_in.total_seconds() <= 0:
        raise ValueError("Token lifetime must be positive.")

    now = datetime.now(timezone.utc)

    # Serialise token issuance for this user.
    db.session.execute(
        select(User.id)
        .where(User.id == user.id)
        .with_for_update(),
    ).scalar_one()

    # Revoke previous outstanding tokens for this purpose.
    db.session.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
            AuthToken.revoked_at.is_(None),
        )
        .values(
            revoked_at=func.greatest(
                now,
                AuthToken.created_at,
            ),
        )
    )

    raw_token = secrets.token_urlsafe(32)

    token = AuthToken(
        user_id=user.id,
        purpose=purpose,
        token_hash=_hash_token(raw_token),
        destination=destination,
        created_at=now,
        expires_at=now + expires_in,
    )

    db.session.add(token)

    return raw_token


def consume_auth_token(
    *,
    raw_token: str,
    purpose: AuthTokenPurpose,
) -> tuple[AuthToken, User]:
    """
    Validate and consume an authentication token.

    Must be called inside the same database transaction as
    the operation authorised by the token.
    """

    if not isinstance(raw_token, str) or not raw_token:
        raise InvalidAuthTokenError

    try:
        token_hash = _hash_token(raw_token)
    except (UnicodeEncodeError, ValueError):
        raise InvalidAuthTokenError from None

    # Obtain the user ID without taking a token-row lock first.
    reference = db.session.execute(
        select(AuthToken.id, AuthToken.user_id)
        .where(AuthToken.token_hash == token_hash),
    ).one_or_none()

    if reference is None:
        raise InvalidAuthTokenError

    # Use the same lock order as issue_auth_token:
    # user first, then token.
    user = db.session.execute(
        select(User)
        .where(User.id == reference.user_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    ).scalar_one_or_none()

    if user is None:
        raise InvalidAuthTokenError

    token = db.session.execute(
        select(AuthToken)
        .where(AuthToken.id == reference.id)
        .with_for_update()
        .execution_options(populate_existing=True),
    ).scalar_one_or_none()

    if token is None:
        raise InvalidAuthTokenError

    now = datetime.now(timezone.utc)

    if (
            token.purpose != purpose
            or token.used_at is not None
            or token.revoked_at is not None
            or token.expires_at <= now
    ):
        raise InvalidAuthTokenError

    # The caller must perform the authorised operation and
    # commit both changes in the same transaction.
    token.used_at = now

    return token, user


def inspect_auth_token(
    *,
    raw_token: str,
    purpose: AuthTokenPurpose,
) -> AuthToken | None:
    """Check a token without consuming it."""

    if not isinstance(raw_token, str) or not raw_token:
        return None

    try:
        token_hash = _hash_token(raw_token)
    except (UnicodeEncodeError, ValueError):
        return None

    now = datetime.now(timezone.utc)

    return db.session.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
            AuthToken.revoked_at.is_(None),
            AuthToken.expires_at > now,
        ),
    )
