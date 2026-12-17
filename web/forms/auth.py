from typing import Mapping, Sequence, Any

from flask import current_app
from flask_wtf import FlaskForm
from wtforms import SelectField
from wtforms.fields.simple import (
    EmailField,
    PasswordField,
    StringField,
    SubmitField,
)
from wtforms.validators import EqualTo

from web.forms.helpers.common import lower_string, strip_string
from web.forms.helpers.contact import (
    email_render_kw,
    email_validators,
    phone_validators,
    phone_render_kw,
)
from web.forms.helpers.passwords import password_render_kw, password_validators
from web.forms.helpers.strings import string_render_kw, string_validators
from web.forms.helpers.timezones import (
    TIMEZONE_CHOICES,
    timezone_render_kw,
    timezone_validators,
)


# ------------------------------------------------------------------------------------------------------
# FORMS
# ------------------------------------------------------------------------------------------------------

class RegisterForm(FlaskForm):
    name = StringField(
        "Name",
        validators=string_validators(
            max_len=250,
            required=True,
            required_message="Please enter your name.",
        ),
        render_kw=string_render_kw(
            max_len=250,
            required=True,
            required_message="Please enter your name.",
            autocomplete=[
                "name",
            ],
            placeholder="Please enter your name.",
        ),
        filters=[strip_string],
    )

    email = EmailField(
        "Email",
        validators=email_validators(),
        render_kw=email_render_kw(
            required_message="Please enter your email.",
            placeholder="example@gmail.com",
        ),
        filters=[
            lower_string,
            strip_string,
        ],
    )

    phone_number = StringField(
        "Phone Number",
        validators=phone_validators(),
        render_kw=phone_render_kw(
            required_message="Please enter your phone number.",
            placeholder="Enter your phone number",
        ),
        filters=[strip_string],
    )

    password = PasswordField(
        "Password",
        validators=password_validators(
            True,
            "Please enter your password.",
        ),
        render_kw=password_render_kw(
            True,
            "Please enter your password.",
        ),
    )

    timezone = SelectField(
        "Time Zone",
        choices=TIMEZONE_CHOICES,
        validators=timezone_validators(required=True),
        render_kw={
            **timezone_render_kw(required=True),
            'data-timezone-select': "true",
        },
        validate_choice=True,
    )

    submit = SubmitField("Register")

    def validate(
        self,
        extra_validators: Mapping[str, Sequence[Any]] | None = None,
    ) -> bool:
        valid = super().validate(extra_validators)

        has_email = bool(self.email.data)
        has_phone_number = bool(self.phone_number.data)

        phone_verification_enabled = current_app.config.get(
            "PHONE_VERIFICATION_ENABLED",
            False,
        )

        if not has_email and not has_phone_number:
            message = (
                "Please enter your email address."
                if not phone_verification_enabled
                else "Please enter your email or phone number."
            )

        elif has_email and has_phone_number:
            message = (
                "Please enter either an email address "
                "or a phone number, not both."
            )

        elif has_phone_number and not phone_verification_enabled:
            message = (
                "Phone-only registration is temporarily unavailable. "
                "Please register using your email address."
            )

        else:
            return valid

        self.form_errors = [
            *self.form_errors,
            message,
        ]

        return False


class LoginForm(FlaskForm):
    email = EmailField(
        "Email",
        validators=email_validators(),
        render_kw=email_render_kw(
            required_message="Please enter your email.",
            placeholder="example@gmail.com",
        ),
        filters=[
            lower_string,
            strip_string,
        ],
    )

    phone_number = StringField(
        "Phone Number",
        validators=phone_validators(),
        render_kw=phone_render_kw(
            required_message="Please enter your phone number.",
            placeholder="Enter your phone number",
        ),
        filters=[strip_string],
    )

    password = PasswordField(
        "Password",
        validators=password_validators(
            True,
            "Please enter your password.",
        ),
        render_kw=password_render_kw(
            True,
            "Please enter your password.",
            True,
        ),
    )

    submit = SubmitField("Login")

    def validate(
        self,
        extra_validators: Mapping[str, Sequence[Any]] | None = None,
    ) -> bool:
        valid = super().validate(extra_validators)

        has_email = bool(self.email.data)
        has_phone_number = bool(self.phone_number.data)

        if not has_email and not has_phone_number:
            message = "Please enter your email or phone number."

        elif has_email and has_phone_number:
            message = (
                "Please enter either an email address "
                "or a phone number, not both."
            )

        else:
            return valid

        self.form_errors = [
            *self.form_errors,
            message,
        ]

        return False


class ReauthenticationForm(FlaskForm):
    password = PasswordField(
        "Password",
        validators=password_validators(
            True,
            "Please enter your password.",
        ),
        render_kw=password_render_kw(
            True,
            "Please enter your password.",
            True,
        ),
    )

    submit = SubmitField("Reauthenticate")


class VerifyTokenForm(FlaskForm):
    submit = SubmitField("Confirm")


class ResendVerificationForm(FlaskForm):
    submit = SubmitField("Resend verification message")


class ForgotPasswordForm(FlaskForm):
    email = EmailField(
        "Email",
        validators=email_validators(
            required=True,
            required_message="Please enter your email address.",
        ),
        render_kw=email_render_kw(
            required=True,
            required_message="Please enter your email address.",
            placeholder="example@gmail.com",
        ),
        filters=[
            lower_string,
            strip_string,
        ],
    )

    submit = SubmitField("Send password reset link")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField(
        "Current password",
        validators=password_validators(
            required=True,
            required_message="Please enter your current password.",
        ),
        render_kw=password_render_kw(
            required=True,
            required_message="Please enter your current password.",
            existing=True,
        ),
    )

    new_password = PasswordField(
        "New password",
        validators=password_validators(
            required=True,
            required_message="Please enter a new password.",
        ),
        render_kw=password_render_kw(
            required=True,
            required_message="Please enter a new password.",
        ),
    )

    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            *password_validators(
                required=True,
                required_message="Please confirm your new password.",
            ),
            EqualTo(
                "new_password",
                message="Your passwords do not match.",
            ),
        ],
        render_kw=password_render_kw(
            required=True,
            required_message="Please confirm your new password.",
        ),
    )

    submit = SubmitField("Change password")


class PasswordResetForm(FlaskForm):
    password = PasswordField(
        "New password",
        validators=password_validators(
            required=True,
            required_message="Please enter a new password.",
        ),
        render_kw=password_render_kw(
            required=True,
            required_message="Please enter a new password.",
        ),
    )

    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            *password_validators(
                required=True,
                required_message="Please confirm your password.",
            ),
            EqualTo(
                "password",
                message="Your passwords do not match.",
            ),
        ],
        render_kw=password_render_kw(
            required=True,
            required_message="Please confirm your password.",
        ),
    )

    submit = SubmitField("Reset password")


class ChangeEmailForm(FlaskForm):
    current_password = PasswordField(
        "Current password",
        validators=password_validators(
            required=True,
            required_message="Please enter your current password.",
        ),
        render_kw=password_render_kw(
            required=True,
            required_message="Please enter your current password.",
            existing=True,
        ),
    )

    email = EmailField(
        "New email address",
        validators=email_validators(
            required=True,
            required_message="Please enter your new email address.",
        ),
        render_kw=email_render_kw(
            required=True,
            required_message="Please enter your new email address.",
            placeholder="example@gmail.com",
        ),
        filters=[
            lower_string,
            strip_string,
        ],
    )

    submit = SubmitField("Request email change")
