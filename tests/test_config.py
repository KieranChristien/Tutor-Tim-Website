import pytest

from web.config import get_env_bool, get_env_group, get_optional_env, get_required_env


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
