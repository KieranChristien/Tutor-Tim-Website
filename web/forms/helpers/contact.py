import phonenumbers
from phonenumbers import NumberParseException
from wtforms import ValidationError
from wtforms.validators import DataRequired, Email, Length, Optional, Regexp

from web.forms.helpers.common import (
    placeholder_render_kw,
    required_render_kw,
    required_validators,
)

# ------------------------------------------------------------------------------------------------------
# PHONE VALIDATION
# ------------------------------------------------------------------------------------------------------

PHONE_MAX_LENGTH = 32
PHONE_INVALID = "Please enter a valid phone number."
PHONE_TOO_LONG = f"Please use {PHONE_MAX_LENGTH} characters or fewer."
PHONE_NOT_POSSIBLE = "This phone number has an invalid length."
PHONE_INPUT_PATTERN = (
    r"^\+?[0-9\s().-]+?"
    r"(?:\s*(?:ext\.?|x|#)\s*\d{1,10})?$"
)


def normalize_phone_number(
    value: str | None,
    region: str,
) -> str | None:
    if not value:
        return None

    phone = phonenumbers.parse(
        value,
        region,
    )

    return phonenumbers.format_number(
        phone,
        phonenumbers.PhoneNumberFormat.E164,
    )


def validate_phone_number(form, field) -> None:
    """Validate and normalise phone numbers to E.164."""

    if not field.data:
        return

    country_field = getattr(form, "country_code", None)
    region = country_field.data if country_field is not None else None

    # Without a country selection, require an international number.
    if not region and not field.data.lstrip().startswith("+"):
        raise ValidationError(
            "Please include the international country code, e.g. +44.",
        )

    try:
        phone = phonenumbers.parse(field.data, region)

    except NumberParseException as exc:
        raise ValidationError(PHONE_INVALID) from exc

    if not phonenumbers.is_possible_number(phone):
        raise ValidationError(PHONE_NOT_POSSIBLE)

    if not phonenumbers.is_valid_number(phone):
        raise ValidationError(PHONE_INVALID)

    field.data = phonenumbers.format_number(
        phone,
        phonenumbers.PhoneNumberFormat.E164,
    )


def phone_validators(
    required: bool = False,
    required_message: str | None = None,
) -> list:
    validators: list = required_validators(
        DataRequired,
        required_message,
    ) if required else [Optional()]

    validators.extend([
        Length(
            max=PHONE_MAX_LENGTH,
            message=PHONE_TOO_LONG,
        ),
        Regexp(
            PHONE_INPUT_PATTERN,
            message=PHONE_INVALID,
        ),
        validate_phone_number,
    ])

    return validators


def phone_render_kw(
    required: bool = False,
    required_message: str | None = None,
    placeholder: str | None = None,
) -> dict:
    render_kw: dict = required_render_kw(required_message) if required else {}
    render_kw.update({
        "type": "tel",
        "pattern": PHONE_INPUT_PATTERN,
        "data-msg-pattern-mismatch": PHONE_INVALID,
        "maxlength": PHONE_MAX_LENGTH,
        "data-msg-too-long": PHONE_TOO_LONG,
        "autocomplete": "tel",
    })

    render_kw.update(placeholder_render_kw(placeholder))

    return render_kw


# ------------------------------------------------------------------------------------------------------
# EMAIL VALIDATION
# ------------------------------------------------------------------------------------------------------

EMAIL_MAX_LENGTH = 254
EMAIL_INVALID = "Please enter a valid email address."
EMAIL_TOO_LONG = f"Please use {EMAIL_MAX_LENGTH} characters or fewer."


def email_validators(
    required: bool = False,
    required_message: str | None = None,
) -> list:
    validators: list = required_validators(
        DataRequired,
        required_message,
    ) if required else [Optional()]

    validators.extend([
        Email(message=EMAIL_INVALID),
        Length(max=EMAIL_MAX_LENGTH, message=EMAIL_TOO_LONG),
    ])

    return validators


def email_render_kw(
    required: bool = False,
    required_message: str | None = None,
    placeholder: str | None = None,
) -> dict:
    render_kw: dict = required_render_kw(required_message) if required else {}
    render_kw.update({
        "type": "email",
        "maxlength": EMAIL_MAX_LENGTH,
        "data-msg-type-mismatch": EMAIL_INVALID,
        "data-msg-too-long": EMAIL_TOO_LONG,
        "autocomplete": "email",
    })

    render_kw.update(placeholder_render_kw(placeholder))

    return render_kw
