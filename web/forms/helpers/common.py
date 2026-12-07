from wtforms.validators import DataRequired, InputRequired


def lower_string(value: str | None):
    """Lowercase string fields."""
    return value.lower() if isinstance(value, str) else value


def strip_string(value: str | None):
    """Remove leading and trailing whitespace from string fields."""
    return value.strip() if isinstance(value, str) else value


def validate_length_bounds(
        min_len: int | None,
        max_len: int | None,
) -> None:
    if min_len is not None and min_len < 0:
        raise ValueError("`min_len` cannot be negative.")

    if max_len is not None and max_len < 0:
        raise ValueError("`max_len` cannot be negative.")

    if min_len is not None and max_len is not None and max_len < min_len:
        raise ValueError("`min_len` cannot be more than `max_len`.")


def placeholder_render_kw(
        placeholder: str | None = None,
) -> dict:
    """Return the placeholder HTML attribute when provided."""
    return (
        {"placeholder": placeholder}
        if placeholder is not None
        else {}
    )


# ------------------------------------------------------------------------------------------------------
# REQUIRED FIELD VALIDATION
# ------------------------------------------------------------------------------------------------------
FIELD_REQUIRED = "This field is required."
RequiredValidatorType = type[DataRequired] | type[InputRequired]


def _required_message(
        message: str | None = None,
) -> str:
    return FIELD_REQUIRED if message is None else message


def required_validators(
        validator_type: RequiredValidatorType = InputRequired,
        message: str | None = None,
) -> list:
    return [
        validator_type(message=_required_message(message))
    ]


def required_render_kw(
        message: str | None = None,
) -> dict:
    return {
        "required": True,
        "data-msg-required": _required_message(message),
    }
