from flask_wtf.file import FileAllowed, FileRequired, FileSize
from wtforms.validators import Optional

from web.forms.helpers.common import required_render_kw

# ------------------------------------------------------------------------------------------------------
# FILE VALIDATION
# ------------------------------------------------------------------------------------------------------

BYTES_PER_MB = 1024 * 1024
IMAGE_EXTENSIONS = {
    "jpg",
    "jpeg",
    "png",
    "gif",
    "webp",
}

IMAGE_INVALID = "Please submit a valid image."
FILE_REQUIRED = "This file is required."
FILE_TOO_LARGE = "File must be {max_size_mb}MB or smaller."


def file_validators(
    max_size_mb: int | None = None, is_image: bool = False, required: bool = False,
    required_message: str | None = None,
) -> list:
    if max_size_mb is not None and max_size_mb < 0:
        raise ValueError("`max_size_mb` cannot be negative.")

    validators: list = [
        FileRequired(
            message=FILE_REQUIRED if required_message is None else required_message,
        ),
    ] if required else [Optional()]

    if max_size_mb is not None:
        validators.append(
            FileSize(
                max_size=max_size_mb * BYTES_PER_MB,
                message=FILE_TOO_LARGE.format(max_size_mb=max_size_mb),
            ),
        )

    if is_image:
        validators.append(
            FileAllowed(
                IMAGE_EXTENSIONS,
                message=IMAGE_INVALID,
            ),
        )

    return validators


def file_render_kw(
    max_size_mb: int | None = None, is_image: bool = False, required: bool = False,
    required_message: str | None = None,
) -> dict:
    if max_size_mb is not None and max_size_mb < 0:
        raise ValueError("`max_size_mb` cannot be negative.")

    render_kw: dict = (
        required_render_kw(
            FILE_REQUIRED if required_message is None else required_message,
        ) if required else {}
    )

    if is_image:
        render_kw["accept"] = ",".join(
            f".{extension}" for extension in IMAGE_EXTENSIONS
        )
        render_kw["data-msg-invalid-file"] = IMAGE_INVALID

    if max_size_mb is not None:
        render_kw["data-max-size-bytes"] = max_size_mb * BYTES_PER_MB
        render_kw["data-msg-file-too-large"] = FILE_TOO_LARGE.format(
            max_size_mb=max_size_mb,
        )

    return render_kw
