import os
from datetime import timedelta

from dotenv import load_dotenv

AUTH_TOKEN_TTLS = {
    "verify_email": timedelta(hours=24),
    "verify_phone": timedelta(minutes=10),
    "reset_password": timedelta(minutes=30),
    "change_email": timedelta(minutes=30),
    "change_phone": timedelta(minutes=10),
    "revert_email_change": timedelta(hours=24),
}


# --------------------------------------------------
# Environment validation
# --------------------------------------------------

def get_required_env(name: str) -> str:
    """Get a required environment variable."""

    value = os.environ.get(name, "").strip()

    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not configured.",
        )

    return value


def get_optional_env(
    name: str,
    default: str | None = None,
) -> str | None:
    """Get an optional environment variable."""

    value = os.environ.get(name, "").strip()

    return value or default


def get_env_group(
    *names: str,
    required: bool = False,
) -> dict[str, str | None]:
    """
    Validate a group of related environment variables.

    If any variable is configured, all must be configured.
    If required=True, all must be configured.
    """

    values = {
        name: get_optional_env(name)
        for name in names
    }

    configured = [
        bool(value)
        for value in values.values()
    ]

    if required and not all(configured):
        missing = [
            name
            for name, value in values.items()
            if not value
        ]

        raise RuntimeError(
            "Missing required environment variables: "
            + ", ".join(missing),
        )

    if any(configured) and not all(configured):
        missing = [
            name
            for name, value in values.items()
            if not value
        ]

        raise RuntimeError(
            "Incomplete environment configuration. "
            "The following variables are missing: "
            + ", ".join(missing),
        )

    return values


def get_env_bool(
    name: str,
    default: bool = False,
) -> bool:
    """Parse an environment variable as a boolean."""

    value = get_optional_env(name)

    if value is None:
        return default

    value = value.lower()

    if value in {"1", "true", "yes", "on"}:
        return True

    if value in {"0", "false", "no", "off"}:
        return False

    raise RuntimeError(
        f"Environment variable '{name}' must be a boolean.",
    )


# --------------------------------------------------
# Application configuration
# --------------------------------------------------

def load_config() -> dict[str, object]:
    """Load application configuration."""

    load_dotenv()

    phone_verification_enabled = get_env_bool(
        "PHONE_VERIFICATION_ENABLED",
        False,
    )

    if phone_verification_enabled:
        raise RuntimeError(
            "PHONE_VERIFICATION_ENABLED cannot be enabled until an SMS "
            "provider and background delivery worker are implemented "
            "and configured.",
        )

    return {
        "SECRET_KEY": get_required_env("FLASK_KEY"),

        "DEBUG": get_env_bool("FLASK_DEBUG"),

        "LOG_LEVEL": (
                get_optional_env("LOG_LEVEL", "INFO") or "INFO"
        ).upper(),

        "SQLALCHEMY_DATABASE_URI": get_required_env(
            "DATABASE_URI",
        ),
        "SQLALCHEMY_ENGINE_OPTIONS": {
            "hide_parameters": True,
        },

        "RATELIMIT_STORAGE_URI": get_optional_env(
            "RATELIMIT_STORAGE_URI",
            "memory://",
        ),
        "RATELIMIT_HMAC_KEY": get_required_env("RATELIMIT_HMAC_KEY"),
        "RATELIMIT_SWALLOW_ERRORS": False,

        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SECURE": get_env_bool(
            "SESSION_COOKIE_SECURE",
            True,
        ),
        "SESSION_COOKIE_SAMESITE": "Lax",

        "REMEMBER_COOKIE_SECURE": True,
        "REMEMBER_COOKIE_HTTPONLY": True,
        "REMEMBER_COOKIE_SAMESITE": "Lax",

        "REMEMBER_COOKIE_DURATION": timedelta(days=14),
        "REMEMBER_COOKIE_REFRESH_EACH_REQUEST": False,

        "AUTH_TOKEN_TTLS": AUTH_TOKEN_TTLS,
        "AUTH_NOTIFICATION_FERNET_KEY": get_required_env(
            "AUTH_NOTIFICATION_FERNET_KEY",
        ),

        "MAILJET_API_KEY": get_optional_env("MAILJET_API_KEY"),
        "MAILJET_SECRET_KEY": get_optional_env("MAILJET_SECRET_KEY"),

        "PUBLIC_BASE_URL": get_optional_env(
            "PUBLIC_BASE_URL",
        ),

        "MAIL_FROM_EMAIL": get_optional_env(
            "MAIL_FROM_EMAIL",
            "noreply@kieran-christien-dev.com",
        ),

        "MAIL_FROM_NAME": get_optional_env(
            "MAIL_FROM_NAME",
            "Tutor Tim",
        ),

        "PHONE_VERIFICATION_ENABLED": phone_verification_enabled,

        "MAX_CONTENT_LENGTH": 106 * 1024 * 1024,
    }
