from urllib.parse import urlparse

from wtforms import ValidationError
from wtforms.validators import DataRequired, Length, Optional, URL

from web.forms.helpers.common import placeholder_render_kw, required_render_kw, required_validators

# ------------------------------------------------------------------------------------------------------
# URL VALIDATION
# ------------------------------------------------------------------------------------------------------

URL_MAX_LENGTH = 2048
URL_INVALID = "Please enter a valid url."
URL_TOO_LONG = f"Please use {URL_MAX_LENGTH} characters or fewer."


def validate_image_url_scheme(_, field) -> None:
    """
    Only allow HTTP and HTTPS image URLs.
    """

    if not field.data:
        return

    parsed = urlparse(field.data)

    if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
    ):
        raise ValidationError(
            "Image URLs must use HTTP or HTTPS."
        )


def url_validators(
        max_len: int = URL_MAX_LENGTH,
        required: bool = False,
        required_message: str | None = None,
) -> list:
    validators: list = (
        required_validators(DataRequired, required_message)
        if required else [Optional()]
    )

    validators.extend([
        URL(message=URL_INVALID),
        Length(
            max=max_len,
            message=f"Please use {max_len} characters or fewer.",
        ),
    ])

    return validators


def url_render_kw(
        max_len: int = URL_MAX_LENGTH,
        required: bool = False,
        required_message: str | None = None,
        placeholder: str | None = None,
) -> dict:
    render_kw = (
        required_render_kw(required_message)
        if required else {}
    )

    render_kw.update({
        "type": "url",
        "maxlength": max_len,
        "data-msg-type-mismatch": URL_INVALID,
        "data-msg-too-long": (
            f"Please use {max_len} characters or fewer."
        ),
        "autocomplete": "url",
    })

    render_kw.update(placeholder_render_kw(placeholder))

    return render_kw