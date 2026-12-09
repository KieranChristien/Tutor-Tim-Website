from typing import Mapping, Sequence, Any

from flask import current_app
from flask_wtf import FlaskForm
from wtforms import SelectField
from wtforms.fields.simple import (
    EmailField,
    PasswordField,
    StringField,
    SubmitField
)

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

class ProfileForm(FlaskForm):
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
                "name"
            ],
            placeholder="Please enter your name.",
        ),
        filters=[strip_string],
    )

    timezone = SelectField(
        "Time Zone",
        choices=TIMEZONE_CHOICES,
        validators=timezone_validators(required=True),
        render_kw={
            **timezone_render_kw(required=True),
            'data-timezone-select': "true"
        },
        validate_choice=True,
    )

    submit = SubmitField("Save Changes")
