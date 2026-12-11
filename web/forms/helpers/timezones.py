from wtforms.fields.choices import SelectChoice
from wtforms.validators import (
    DataRequired,
    Optional,
    ValidationError,
)
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from web.forms.helpers.common import required_render_kw, required_validators

# ------------------------------------------------------------------------------------------------------
# TIME ZONE VALIDATION
# ------------------------------------------------------------------------------------------------------
TIMEZONE_REQUIRED = "Please select a time zone."
TIMEZONE_INVALID = "Please select a valid time zone."

# Use IANA time zone identifiers as both the stored values and labels.
TIMEZONE_NAMES = frozenset(available_timezones())

TIMEZONE_CHOICES = [
    SelectChoice("", "Select a time zone"),
    *[
        SelectChoice(name, name)
        for name in sorted(TIMEZONE_NAMES, key=str.casefold)
    ],
]


def validate_timezone(form, field) -> None:
    """Validate that the selected value is a supported IANA time zone."""

    name = field.data

    if not isinstance(name, str) or name not in TIMEZONE_NAMES:
        raise ValidationError(TIMEZONE_INVALID)

    try:
        ZoneInfo(name)

    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        raise ValidationError(TIMEZONE_INVALID) from exc


def timezone_validators(required: bool = False) -> list:
    validators: list = (
        required_validators(DataRequired, TIMEZONE_REQUIRED)
        if required
        else [Optional()]
    )

    validators.append(validate_timezone)

    return validators


def timezone_render_kw(required: bool = False) -> dict:
    render_kw: dict = (
        required_render_kw(TIMEZONE_REQUIRED)
        if required
        else {}
    )

    render_kw["data-msg-invalid-choice"] = TIMEZONE_INVALID

    return render_kw
