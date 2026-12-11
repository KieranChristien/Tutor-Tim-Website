from web.forms.helpers.strings import string_render_kw, string_validators

# ------------------------------------------------------------------------------------------------------
# PASSWORD VALIDATION
# ------------------------------------------------------------------------------------------------------

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 256


def password_validators(
    required: bool = False,
    required_message: str | None = None,
) -> list:
    return string_validators(
        PASSWORD_MIN_LENGTH,
        PASSWORD_MAX_LENGTH,
        required,
        required_message,
    )


def password_render_kw(
    required: bool = False,
    required_message: str | None = None,
    existing: bool = False,
    placeholder: str | None = None,
) -> dict:
    render_kw = string_render_kw(
        min_len=PASSWORD_MIN_LENGTH,
        max_len=PASSWORD_MAX_LENGTH,
        required=required,
        required_message=required_message,
        placeholder=placeholder,
    )
    render_kw["autocomplete"] = "current-password" if existing else "new-password"
    return render_kw
