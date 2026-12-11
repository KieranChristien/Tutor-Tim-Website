from flask_wtf import FlaskForm
from wtforms import SelectField
from wtforms.fields.simple import (
    StringField,
    SubmitField,
)

from web.forms.helpers.common import strip_string
from web.forms.helpers.strings import string_render_kw, string_validators
from web.forms.helpers.timezones import (
    TIMEZONE_CHOICES,
    timezone_render_kw,
    timezone_validators,
)


# ------------------------------------------------------------------------------------------------------
# FORMS
# ------------------------------------------------------------------------------------------------------

class AccountForm(FlaskForm):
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

    submit = SubmitField("Save Changes")
