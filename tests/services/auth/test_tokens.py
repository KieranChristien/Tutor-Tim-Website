import hashlib

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from web import db
from web.models.auth import (
    AuthToken,
    AuthTokenPurpose,
)
from web.services.auth.tokens import (
    InvalidAuthTokenError,
    consume_auth_token,
    inspect_auth_token,
    issue_auth_token,
)


# ==================================================
# HELPERS
# ==================================================

def issue_email_verification_token(user):
    return issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
        destination=user.email,
        expires_in=timedelta(hours=24),
    )


def find_token(raw_token):
    token_hash = hashlib.sha256(
        raw_token.encode("ascii"),
    ).hexdigest()

    return db.session.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
        ),
    )


# ==================================================
# TOKEN STORAGE
# ==================================================

def test_auth_token_stores_hash_instead_of_raw_token(
    user_factory,
):
    user = user_factory(
        email="token-storage@example.test",
    )

    raw_token = issue_email_verification_token(user)

    token = find_token(raw_token)

    assert token is not None

    expected_hash = hashlib.sha256(
        raw_token.encode("ascii"),
    ).hexdigest()

    assert token.token_hash == expected_hash

    assert token.token_hash != raw_token

    assert raw_token not in token.token_hash

    assert token.purpose == AuthTokenPurpose.VERIFY_EMAIL

    assert token.destination == user.email


def test_issued_token_is_valid_before_expiration(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    token = inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    assert token is not None

    assert token.used_at is None

    assert token.revoked_at is None

    assert token.expires_at > datetime.now(timezone.utc)


def test_inspecting_token_does_not_consume_it(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    first = inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    second = inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    assert first is not None

    assert second is not None

    assert first.id == second.id

    assert first.used_at is None


# ==================================================
# TOKEN PURPOSE
# ==================================================

def test_auth_token_is_rejected_for_wrong_purpose(
    user_factory,
):
    user = user_factory()

    raw_token = issue_auth_token(
        user=user,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
        destination=user.email,
        expires_in=timedelta(hours=24),
    )

    with pytest.raises(InvalidAuthTokenError):
        consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.RESET_PASSWORD,
        )

    token = find_token(raw_token)

    assert token is not None

    assert token.used_at is None

    assert token.revoked_at is None


def test_wrong_purpose_does_not_prevent_correct_token_usage(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    with pytest.raises(InvalidAuthTokenError):
        consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.RESET_PASSWORD,
        )

    token, returned_user = consume_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    assert returned_user.id == user.id

    assert token.used_at is not None


# ==================================================
# TOKEN EXPIRATION
# ==================================================

def test_expired_auth_token_cannot_be_inspected(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    token = find_token(raw_token)

    assert token is not None

    now = datetime.now(timezone.utc)

    token.created_at = now - timedelta(hours=2)

    token.expires_at = now - timedelta(hours=1)

    db.session.flush()

    inspected = inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    assert inspected is None


def test_expired_auth_token_cannot_be_consumed(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    token = find_token(raw_token)

    assert token is not None

    now = datetime.now(timezone.utc)

    token.created_at = now - timedelta(hours=2)

    token.expires_at = now - timedelta(hours=1)

    db.session.flush()

    with pytest.raises(InvalidAuthTokenError):
        consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.VERIFY_EMAIL,
        )


def test_zero_or_negative_token_lifetime_is_rejected(
    user_factory,
):
    user = user_factory()

    for lifetime in (
            timedelta(0),
            timedelta(seconds=-1),
    ):
        with pytest.raises(ValueError):
            issue_auth_token(
                user=user,
                purpose=AuthTokenPurpose.VERIFY_EMAIL,
                destination=user.email,
                expires_in=lifetime,
            )


# ==================================================
# TOKEN REVOCATION
# ==================================================

def test_revoked_auth_token_cannot_be_inspected(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    token = find_token(raw_token)

    assert token is not None

    token.revoked_at = datetime.now(timezone.utc)

    db.session.flush()

    inspected = inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    assert inspected is None


def test_revoked_auth_token_cannot_be_consumed(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    token = find_token(raw_token)

    assert token is not None

    token.revoked_at = datetime.now(timezone.utc)

    db.session.flush()

    with pytest.raises(InvalidAuthTokenError):
        consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.VERIFY_EMAIL,
        )


def test_issuing_new_token_revokes_previous_outstanding_token(
    user_factory,
):
    user = user_factory()

    first_token = issue_email_verification_token(user)

    second_token = issue_email_verification_token(user)

    first_record = find_token(first_token)

    second_record = find_token(second_token)

    assert first_record is not None

    assert second_record is not None

    assert first_record.id != second_record.id

    assert first_record.revoked_at is not None

    assert second_record.revoked_at is None

    assert inspect_auth_token(
        raw_token=first_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    ) is None

    assert inspect_auth_token(
        raw_token=second_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    ) is not None


# ==================================================
# SINGLE-USE TOKEN BEHAVIOUR
# ==================================================

def test_auth_token_can_only_be_consumed_once(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    token, returned_user = consume_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    assert returned_user.id == user.id

    assert token.used_at is not None

    db.session.commit()

    with pytest.raises(InvalidAuthTokenError):
        consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.VERIFY_EMAIL,
        )


def test_used_auth_token_cannot_be_inspected(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    token, _ = consume_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    )

    db.session.commit()

    assert token.used_at is not None

    assert inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    ) is None


# ==================================================
# MALFORMED TOKENS
# ==================================================

@pytest.mark.parametrize(
    "raw_token",
    [
        "",
        None,
        "invalid-token",
        "☃",
    ],
)
def test_malformed_token_cannot_be_inspected(
    raw_token,
):
    assert inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.VERIFY_EMAIL,
    ) is None


@pytest.mark.parametrize(
    "raw_token",
    [
        "",
        None,
        "invalid-token",
        "☃",
    ],
)
def test_malformed_token_cannot_be_consumed(
    raw_token,
):
    with pytest.raises(InvalidAuthTokenError):
        consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.VERIFY_EMAIL,
        )


def test_issuing_auth_token_does_not_commit_caller_transaction(
    user_factory,
):
    user = user_factory()

    raw_token = issue_email_verification_token(user)

    # Roll back before querying, so the query cannot autoflush
    # a pending token and make the test pass accidentally.
    db.session.rollback()

    assert find_token(raw_token) is None
