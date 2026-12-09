from io import BytesIO
from types import SimpleNamespace

import pytest
from werkzeug.datastructures import FileStorage
from wtforms.validators import StopValidation, ValidationError

from web.forms.helpers.contact import (
    email_validators,
    phone_validators,
)
from web.forms.helpers.files import file_validators
from web.forms.helpers.numbers import range_validators
from web.forms.helpers.passwords import password_validators
from web.forms.helpers.strings import string_validators
from web.forms.helpers.urls import url_validators


def run_validators(validators, value, *, form=None):
    """Run a WTForms validator chain against a lightweight field stub."""

    raw_data = (
        []
        if value is None or value == ""
        else [str(value)]
    )

    field = SimpleNamespace(
        data=value,
        raw_data=raw_data,
        errors=[],
        gettext=lambda message: message,
    )

    for validator in validators:
        validator(form, field)

    return field


# ==================================================
# STRING VALIDATION
# ==================================================

def test_string_validators_accept_valid_length():
    validators = string_validators(
        min_len=2,
        max_len=5,
        required=True,
    )

    assert run_validators(validators, "pear").data == "pear"


@pytest.mark.parametrize("value", ["a", "orange"])
def test_string_validators_reject_invalid_length(value):
    validators = string_validators(
        min_len=2,
        max_len=5,
        required=True,
    )

    with pytest.raises(ValidationError):
        run_validators(validators, value)


def test_string_validators_reject_empty_required_value():
    validators = string_validators(
        min_len=2,
        max_len=5,
        required=True,
    )

    with pytest.raises(StopValidation):
        run_validators(validators, "")


# ==================================================
# PASSWORD VALIDATION
# ==================================================

def test_password_validators_accept_valid_password():
    validators = password_validators(required=True)

    assert run_validators(
        validators,
        "CorrectHorse123",
    ).data == "CorrectHorse123"


@pytest.mark.parametrize(
    "password",
    [
        "short",
        "p" * 257,
    ],
)
def test_password_validators_reject_invalid_length(password):
    with pytest.raises(ValidationError):
        run_validators(
            password_validators(required=True),
            password,
        )


# ==================================================
# EMAIL VALIDATION
# ==================================================

def test_email_validators_accept_valid_email():
    validators = email_validators(required=True)

    assert run_validators(
        validators,
        "student@example.com",
    ).data == "student@example.com"


def test_email_validators_reject_invalid_email():
    with pytest.raises(ValidationError):
        run_validators(
            email_validators(required=True),
            "not-an-email-address",
        )


# ==================================================
# PHONE VALIDATION
# ==================================================

def test_phone_validators_normalise_to_e164():
    form = SimpleNamespace(
        country_code=SimpleNamespace(data="ZA"),
    )

    field = run_validators(
        phone_validators(required=True),
        "082 123 4567",
        form=form,
    )

    assert field.data == "+27821234567"


def test_phone_validators_reject_impossible_number():
    form = SimpleNamespace(
        country_code=SimpleNamespace(data="ZA"),
    )

    with pytest.raises(ValidationError):
        run_validators(
            phone_validators(required=True),
            "123",
            form=form,
        )


# ==================================================
# RANGE VALIDATION
# ==================================================

def test_range_validators_accept_value_within_bounds():
    validators = range_validators(
        min_value=1,
        max_value=5,
        required=True,
    )

    assert run_validators(validators, 3).data == 3


@pytest.mark.parametrize("value", [0, 6])
def test_range_validators_reject_value_outside_bounds(value):
    validators = range_validators(
        min_value=1,
        max_value=5,
        required=True,
    )

    with pytest.raises(ValidationError):
        run_validators(validators, value)


# ==================================================
# URL VALIDATION
# ==================================================

def test_url_validators_accept_valid_url():
    validators = url_validators(required=True)

    assert run_validators(
        validators,
        "https://example.com/path",
    ).data == "https://example.com/path"


def test_url_validators_reject_invalid_url():
    with pytest.raises(ValidationError):
        run_validators(
            url_validators(required=True),
            "not a URL",
        )


# ==================================================
# FILE VALIDATION
# ==================================================

def test_file_validators_reject_unsupported_image_extension():
    uploaded_file = FileStorage(
        stream=BytesIO(b"test file"),
        filename="document.txt",
    )

    validators = file_validators(
        is_image=True,
        required=True,
    )

    with pytest.raises(StopValidation, match="Please submit a valid image."):
        run_validators(validators, uploaded_file)


def test_file_validators_reject_missing_required_file():
    validators = file_validators(required=True)

    with pytest.raises(StopValidation):
        run_validators(validators, None)
