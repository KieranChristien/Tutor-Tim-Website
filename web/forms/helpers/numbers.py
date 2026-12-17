from decimal import Decimal
from math import isfinite
from typing import Literal, Sequence

from wtforms.validators import InputRequired, NumberRange, Optional

from web.forms.helpers.common import required_render_kw, required_validators
from web.forms.helpers.types import AutocompletePart


# ------------------------------------------------------------------------------------------------------
# RANGE VALIDATION
# ------------------------------------------------------------------------------------------------------
RangeType = Decimal | float | int | None

def validate_range_bounds(
    min_value: RangeType = None,
    max_value: RangeType = None,
):
    if min_value is not None and not isfinite(min_value):
        raise ValueError("`min_value` must be finite.")

    if max_value is not None and not isfinite(max_value):
        raise ValueError("`max_value` must be finite.")

    if (
            min_value is not None
            and max_value is not None
            and max_value < min_value
    ):
        raise ValueError("`min_value` cannot be greater than `max_value`.")


def range_validators(
    min_value: RangeType = None,
    max_value: RangeType = None,
    required: bool = False,
    required_message: str | None = None,
) -> list:
    validate_range_bounds(min_value, max_value)

    validators: list = (
        required_validators(InputRequired, required_message)
        if required
        else [Optional()]
    )

    if min_value is not None:
        validators.append(
            NumberRange(
                min=min_value,
                message=f"Please choose a value of at least {min_value}.",
            ),
        )

    if max_value is not None:
        validators.append(
            NumberRange(
                max=max_value,
                message=f"Please choose a value of {max_value} or less.",
            ),
        )

    return validators


def range_render_kw(
    min_value: RangeType = None,
    max_value: RangeType = None,
    step: RangeType = None,
    required: bool = False,
    required_message: str | None = None,
    autocomplete: Sequence[AutocompletePart] | Literal["on", "off"] | None = None,
    input_type: str | None = "range",
) -> dict:
    validate_range_bounds(min_value, max_value)

    if step is not None:
        if not isfinite(step):
            raise ValueError("`step` must be finite.")

        if step <= 0:
            raise ValueError("`step` must be greater than zero.")

    render_kw: dict = (
        required_render_kw(required_message)
        if required
        else {}
    )

    if min_value is not None:
        render_kw["min"] = min_value
        render_kw["data-msg-range-underflow"] = (
            f"Range must be {min_value} or more."
        )

    if max_value is not None:
        render_kw["max"] = max_value
        render_kw["data-msg-range-overflow"] = (
            f"Range must be {max_value} or less."
        )

    if step is not None:
        render_kw["step"] = step

    if autocomplete is not None:
        render_kw["autocomplete"] = (
            autocomplete
            if isinstance(autocomplete, str)
            else " ".join(map(str, autocomplete))
        )

    if input_type is not None:
        render_kw["type"] = input_type

    return render_kw
