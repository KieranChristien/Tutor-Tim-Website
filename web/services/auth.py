import hashlib
import secrets

from sqlalchemy.exc import IntegrityError

from web.extensions import db
from web.models.user import User
from web.security.passwords import verify_password_hash, hash_password
from web.services.database import get_constraint_name


class UserRegistrationError(Exception):
    """Base exception for user registration."""


class UserAlreadyRegisteredError(UserRegistrationError):
    """Raised when the email address is already registered."""


class UserLoginError(Exception):
    """Base exception for user login."""


class InvalidCredentialsError(UserLoginError):
    """Raised when the supplied login credentials are invalid."""


def is_identifier_verified(
        user: User,
        *,
        email: str | None,
        phone_number: str | None,
) -> bool:
    """
    Check whether the exact identifier used for login
    has been verified.
    """

    if email:
        return user.email_verified_at is not None

    if phone_number:
        return user.phone_verified_at is not None

    return False


def generate_auth_token() -> tuple[str, str]:
    """Generate a raw authentication token and its SHA-256 hash."""

    raw_token = secrets.token_urlsafe(32)

    token_hash = hashlib.sha256(
        raw_token.encode("ascii")
    ).hexdigest()

    return raw_token, token_hash


def verify_user_password(
        user: User | None,
        password: str,
) -> bool:
    """
    Verify a user's password and account eligibility.

    This function does not modify the authentication session.
    """

    eligible = (
            user is not None
            and user.is_active
            and user.deleted_at is None
            and user.anonymized_at is None
    )

    password_hash = (
        user.password_hash
        if eligible and user is not None
        else None
    )

    password_valid = verify_password_hash(
        password_hash,
        password,
    )

    return bool(eligible and password_valid)


def register_user(
        *,
        name: str,
        email: str | None,
        phone_number: str | None,
        password: str,
        timezone: str,
) -> User:
    """Register a user using an email address or phone number."""

    email = email.strip().lower() if email and email.strip() else None
    phone_number = (
        phone_number.strip()
        if phone_number and phone_number.strip()
        else None
    )

    # Exactly one identifier must be provided.
    if (email is None) == (phone_number is None):
        raise UserRegistrationError(
            "Provide exactly one email address or phone number."
        )

    if email:
        statement = db.select(User).where(
            User.email == email,
        )
    else:
        statement = db.select(User).where(
            User.phone_number == phone_number,
        )

    existing_user = db.session.execute(statement).scalar_one_or_none()

    if existing_user:
        raise UserAlreadyRegisteredError(
            f"{'Email address' if email else 'Phone number'} is already registered."
        )

        # TODO: Handle trying to register deleted/anonymised users in the future

    password_hash = hash_password(password)

    new_user = User(
        name=name,
        email=email,
        phone_number=phone_number,
        password_hash=password_hash,
        timezone=timezone,
    )

    try:
        with db.session.begin_nested():
            db.session.add(new_user)
            db.session.flush()
    except IntegrityError as error:
        constraint = get_constraint_name(error)

        if constraint == "uq_users_email":
            raise UserAlreadyRegisteredError(
                "Email address is already registered."
            ) from error

        if constraint == "uq_users_phone_number":
            raise UserAlreadyRegisteredError(
                "Phone number is already registered."
            ) from error

        raise

    return new_user


def authenticate_user(
        *,
        email: str | None,
        phone_number: str | None,
        password: str,
) -> User:
    """Authenticate a user using an email address or phone number."""

    email = email.strip().lower() if email and email.strip() else None
    phone_number = (
        phone_number.strip()
        if phone_number and phone_number.strip()
        else None
    )

    # Exactly one identifier must be provided.
    if (email is None) == (phone_number is None):
        raise UserLoginError(
            "Provide exactly one email address or phone number."
        )

    if email:
        statement = db.select(User).where(
            User.email == email,
        )
    else:
        statement = db.select(User).where(
            User.phone_number == phone_number,
        )

    user = db.session.execute(statement).scalar_one_or_none()

    password_valid = verify_user_password(
        user,
        password,
    )

    if user is None or not password_valid:
        raise InvalidCredentialsError(
            "Invalid email/phone number or password."
        )

    return user
