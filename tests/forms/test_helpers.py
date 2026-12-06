from types import SimpleNamespace

import pytest
from wtforms import ValidationError

from web.forms.helpers.common import (
    placeholder_render_kw,
    required_render_kw,
    strip_string,
    validate_length_bounds,
)
from web.forms.helpers.contact import (
    email_render_kw,
    email_validators,
    normalize_phone_number,
    phone_render_kw,
    phone_validators,
    validate_phone_number,
)
from web.forms.helpers.files import file_render_kw, file_validators
from web.forms.helpers.numbers import range_render_kw, range_validators
from web.forms.helpers.passwords import password_render_kw, password_validators
from web.forms.helpers.strings import string_render_kw, string_validators
from web.forms.helpers.types import section_token
from web.forms.helpers.urls import url_render_kw, url_validators, validate_image_url_scheme


def test_strip_string_only_strips_strings():
    assert strip_string("  hello  ") == "hello"
    assert strip_string(None) is None
    assert strip_string(42) == 42


def test_validate_length_bounds_accepts_valid_bounds():
    validate_length_bounds(2, 8)
    validate_length_bounds(None, 8)
    validate_length_bounds(2, None)


@pytest.mark.parametrize("minimum,maximum", [(-1, 5), (1, -1), (5, 4)])
def test_validate_length_bounds_rejects_invalid_bounds(minimum, maximum):
    with pytest.raises(ValueError):
        validate_length_bounds(minimum, maximum)


def test_placeholder_and_required_render_attributes():
    assert placeholder_render_kw() == {}
    assert placeholder_render_kw("Your name") == {"placeholder": "Your name"}
    assert required_render_kw() == {
        "required": True,
        "data-msg-required": "This field is required.",
    }
    assert required_render_kw("Custom") ["data-msg-required"] == "Custom"


def test_string_helpers_build_validation_and_render_attributes():
    validators = string_validators(2, 10, required=True)
    assert len(validators) == 3
    attrs = string_render_kw(
        min_len=2,
        max_len=10,
        required=True,
        autocomplete=["given-name", "section-profile"],
        placeholder="Name",
    )
    assert attrs["minlength"] == 2
    assert attrs["maxlength"] == 10
    assert attrs["required"] is True
    assert attrs["autocomplete"] == "given-name section-profile"
    assert attrs["placeholder"] == "Name"


def test_password_helpers_enforce_and_render_expected_limits():
    assert len(password_validators(required=True)) == 3
    new_attrs = password_render_kw(required=True)
    old_attrs = password_render_kw(existing=True)
    assert new_attrs["minlength"] == 8
    assert new_attrs["maxlength"] == 256
    assert new_attrs["autocomplete"] == "new-password"
    assert old_attrs["autocomplete"] == "current-password"


def test_email_helpers_set_length_and_autocomplete():
    assert len(email_validators(required=True)) == 3
    attrs = email_render_kw(required=True, placeholder="you@example.com")
    assert attrs["type"] == "email"
    assert attrs["maxlength"] == 254
    assert attrs["autocomplete"] == "email"
    assert attrs["placeholder"] == "you@example.com"


def test_phone_helpers_render_tel_attributes():
    assert len(phone_validators(required=True)) == 4
    attrs = phone_render_kw(required=True)
    assert attrs["type"] == "tel"
    assert attrs["maxlength"] == 32
    assert attrs["autocomplete"] == "tel"
    assert "pattern" in attrs


def test_phone_normalisation_returns_e164():
    assert normalize_phone_number("082 123 4567", "ZA") == "+27821234567"


def test_phone_validation_requires_region_or_international_prefix():
    with pytest.raises(ValidationError, match="international country code"):
        validate_phone_number(
            SimpleNamespace(country_code=SimpleNamespace(data=None)),
            SimpleNamespace(data="0821234567"),
        )


def test_phone_validation_normalises_valid_number():
    field = SimpleNamespace(data="082 123 4567")
    form = SimpleNamespace(country_code=SimpleNamespace(data="ZA"))
    validate_phone_number(form, field)
    assert field.data == "+27821234567"


def test_phone_validation_rejects_impossible_number():
    field = SimpleNamespace(data="123")
    form = SimpleNamespace(country_code=SimpleNamespace(data="ZA"))
    with pytest.raises(ValidationError):
        validate_phone_number(form, field)


def test_url_helpers_and_image_scheme_validation():
    assert len(url_validators(required=True)) == 3
    attrs = url_render_kw(max_len=100, required=True)
    assert attrs["type"] == "url"
    assert attrs["maxlength"] == 100
    validate_image_url_scheme(None, SimpleNamespace(data="https://example.test/image.png"))
    validate_image_url_scheme(None, SimpleNamespace(data="http://example.test/image.png"))
    for unsafe in ("javascript:alert(1)", "file:///etc/passwd", "data:image/png;base64,abc"):
        with pytest.raises(ValidationError):
            validate_image_url_scheme(None, SimpleNamespace(data=unsafe))


def test_number_helpers_validate_ranges_and_steps():
    assert len(range_validators(1, 5, required=True)) == 3
    attrs = range_render_kw(1, 5, step=1, required=True, autocomplete="off")
    assert attrs["type"] == "range"
    assert attrs["min"] == 1
    assert attrs["max"] == 5
    assert attrs["step"] == 1
    assert attrs["autocomplete"] == "off"
    with pytest.raises(ValueError):
        range_validators(5, 1)
    with pytest.raises(ValueError):
        range_render_kw(step=0)


def test_file_helpers_build_size_and_image_attributes():
    assert len(file_validators(max_size_mb=2, is_image=True, required=True)) == 3
    attrs = file_render_kw(max_size_mb=2, is_image=True, required=True)
    assert ".png" in attrs["accept"]
    assert attrs["data-max-size-bytes"] == 2 * 1024 * 1024
    assert attrs["required"] is True
    with pytest.raises(ValueError):
        file_validators(max_size_mb=-1)


def test_section_token_accepts_alphanumeric_and_rejects_spaces():
    assert str(section_token("profile2")) == "section-profile2"
    with pytest.raises(ValueError):
        section_token("user profile")
