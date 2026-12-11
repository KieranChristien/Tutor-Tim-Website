from typing import Literal, Sequence

from wtforms.validators import DataRequired, Length, Optional

from web.forms.helpers.common import (
    placeholder_render_kw,
    required_render_kw,
    required_validators,
    validate_length_bounds,
)
from web.forms.helpers.types import AutocompletePart


# ------------------------------------------------------------------------------------------------------
# STRING VALIDATION
# ------------------------------------------------------------------------------------------------------
def string_validators(
    min_len: int | None = None,
    max_len: int | None = None,
    required: bool = False,
    required_message: str | None = None,
) -> list:
    validate_length_bounds(min_len, max_len)

    validators: list = required_validators(
        DataRequired,
        required_message,
    ) if required else [Optional()]

    if min_len is not None:
        validators.append(
            Length(min=min_len, message=f"Please use at least {min_len} characters."),
        )

    if max_len is not None:
        validators.append(
            Length(max=max_len, message=f"Please use {max_len} characters or fewer."),
        )

    return validators


def string_render_kw(
    min_len: int | None = None,
    max_len: int | None = None,
    required: bool = False,
    required_message: str | None = None,
    autocomplete: Sequence[AutocompletePart] | Literal["on", "off"] | None = None,
    placeholder: str | None = None,
) -> dict:
    validate_length_bounds(min_len, max_len)

    render_kw: dict = required_render_kw(required_message) if required else {}

    if min_len is not None:
        render_kw["minlength"] = min_len
        render_kw["data-msg-too-short"] = f"Please use at least {min_len} characters."

    if max_len is not None:
        render_kw["maxlength"] = max_len
        render_kw["data-msg-too-long"] = f"Please use {max_len} characters or fewer."

    if autocomplete is not None:
        render_kw["autocomplete"] = (
            autocomplete
            if isinstance(autocomplete, str)
            else " ".join(map(str, autocomplete))
        )

    render_kw.update(placeholder_render_kw(placeholder))

    return render_kw
