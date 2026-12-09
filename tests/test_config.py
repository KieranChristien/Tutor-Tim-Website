import pytest

from web.config import (
    get_env_bool,
    get_env_group,
    get_optional_env,
    get_required_env,
    load_config,
)


def test_get_required_env_returns_trimmed_value(monkeypatch):
    monkeypatch.setenv("TEST_REQUIRED", "  configured  ")
    assert get_required_env("TEST_REQUIRED") == "configured"


def test_get_required_env_rejects_missing_or_blank(monkeypatch):
    monkeypatch.delenv("TEST_REQUIRED", raising=False)
    with pytest.raises(RuntimeError, match="TEST_REQUIRED"):
        get_required_env("TEST_REQUIRED")
    monkeypatch.setenv("TEST_REQUIRED", "  ")
    with pytest.raises(RuntimeError, match="TEST_REQUIRED"):
        get_required_env("TEST_REQUIRED")


def test_get_optional_env_uses_default(monkeypatch):
    monkeypatch.delenv("TEST_OPTIONAL", raising=False)
    assert get_optional_env("TEST_OPTIONAL", "fallback") == "fallback"
    monkeypatch.setenv("TEST_OPTIONAL", "  value  ")
    assert get_optional_env("TEST_OPTIONAL", "fallback") == "value"


def test_get_env_group_allows_all_missing_when_optional(monkeypatch):
    monkeypatch.delenv("TEST_A", raising=False)
    monkeypatch.delenv("TEST_B", raising=False)
    assert get_env_group("TEST_A", "TEST_B") == {"TEST_A": None, "TEST_B": None}


def test_get_env_group_accepts_complete_group(monkeypatch):
    monkeypatch.setenv("TEST_A", "one")
    monkeypatch.setenv("TEST_B", "two")
    assert get_env_group("TEST_A", "TEST_B") == {"TEST_A": "one", "TEST_B": "two"}


def test_get_env_group_rejects_partial_group(monkeypatch):
    monkeypatch.setenv("TEST_A", "one")
    monkeypatch.delenv("TEST_B", raising=False)
    with pytest.raises(RuntimeError, match="Incomplete environment configuration"):
        get_env_group("TEST_A", "TEST_B")


def test_get_env_group_rejects_missing_required_group(monkeypatch):
    monkeypatch.delenv("TEST_A", raising=False)
    monkeypatch.delenv("TEST_B", raising=False)
    with pytest.raises(RuntimeError, match="Missing required environment variables"):
        get_env_group("TEST_A", "TEST_B", required=True)


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", "yes", "on"])
def test_get_env_bool_parses_true_values(monkeypatch, raw):
    monkeypatch.setenv("TEST_BOOL", raw)
    assert get_env_bool("TEST_BOOL") is True


@pytest.mark.parametrize("raw", ["0", "false", "FALSE", "no", "off"])
def test_get_env_bool_parses_false_values(monkeypatch, raw):
    monkeypatch.setenv("TEST_BOOL", raw)
    assert get_env_bool("TEST_BOOL", default=True) is False


def test_get_env_bool_uses_default_when_missing(monkeypatch):
    monkeypatch.delenv("TEST_BOOL", raising=False)
    assert get_env_bool("TEST_BOOL") is False
    assert get_env_bool("TEST_BOOL", default=True) is True


def test_get_env_bool_rejects_invalid_value(monkeypatch):
    monkeypatch.setenv("TEST_BOOL", "sometimes")
    with pytest.raises(RuntimeError, match="must be a boolean"):
        get_env_bool("TEST_BOOL")


def _set_required_application_environment(monkeypatch):
    """
    Configure the minimum environment required by load_config().

    Disable dotenv loading so a developer's local .env file cannot
    unexpectedly affect configuration tests.
    """

    monkeypatch.setattr(
        "web.config.load_dotenv",
        lambda: None,
    )

    monkeypatch.setenv(
        "FLASK_KEY",
        "test-secret-key",
    )

    monkeypatch.setenv(
        "DATABASE_URI",
        "postgresql+psycopg://postgres:postgres@localhost/tutor_tim_test",
    )

    monkeypatch.setenv(
        "RATELIMIT_HMAC_KEY",
        "test-rate-limit-key",
    )

    monkeypatch.setenv(
        "AUTH_NOTIFICATION_FERNET_KEY",
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
    )

    monkeypatch.setenv(
        "FLASK_DEBUG",
        "false",
    )


def test_load_config_keeps_unfinished_phone_verification_disabled(
        monkeypatch,
):
    _set_required_application_environment(monkeypatch)

    monkeypatch.delenv(
        "PHONE_VERIFICATION_ENABLED",
        raising=False,
    )

    monkeypatch.delenv(
        "SESSION_COOKIE_SECURE",
        raising=False,
    )

    config = load_config()

    assert config["PHONE_VERIFICATION_ENABLED"] is False

    assert config["SESSION_COOKIE_SECURE"] is True

    assert config["SESSION_COOKIE_HTTPONLY"] is True

    assert config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_load_config_rejects_phone_verification_without_sms_delivery(
        monkeypatch,
):
    _set_required_application_environment(monkeypatch)

    monkeypatch.setenv(
        "PHONE_VERIFICATION_ENABLED",
        "true",
    )

    with pytest.raises(
            RuntimeError,
            match="SMS provider and background delivery worker",
    ):
        load_config()
