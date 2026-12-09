import pytest

from web.routes.auth import _is_safe_url


# ==================================================
# SAFE REDIRECT VALIDATION
# ==================================================

@pytest.mark.parametrize(
    "target",
    [
        "/",
        "/privacy",
        "/login",
        "/privacy?section=terms",
        "/search?q=English%20lessons",
        "/account/profile",
    ],
)
def test_safe_local_redirects_are_accepted(
        target,
):
    assert _is_safe_url(target) is True


@pytest.mark.parametrize(
    "target",
    [
        None,
        "",
        "https://attacker.example",
        "http://attacker.example",
        "//attacker.example",
        "///attacker.example",
        "javascript:alert(1)",
        "data:text/html,test",
        r"/\attacker.example",
        "/\r\nLocation: https://attacker.example",
        "/path\x00value",
    ],
)
def test_unsafe_redirects_are_rejected(
        target,
):
    assert _is_safe_url(target) is False
