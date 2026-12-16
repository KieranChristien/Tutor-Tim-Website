from flask_wtf import FlaskForm

from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional

from web.forms.helpers.common import strip_string


class AdminStudentSearchForm(FlaskForm):
    class Meta:
        # This form is submitted through GET.
        # It must not require a CSRF token.
        csrf = False

    q = StringField(
        "Search students",
        validators=[
            Optional(),
            Length(
                max=100,
                message="Search terms must be 100 characters or fewer.",
            ),
        ],
        filters=[strip_string],
        render_kw={
            "maxlength": 100,
            "placeholder": "Name, email or phone number",
        },
    )

    status = SelectField(
        "Account status",
        choices=[
            ("all", "All students"),
            ("active", "Active"),
            ("inactive", "Inactive"),
        ],
        default="all",
    )


class StudentStatusForm(FlaskForm):
    reason = TextAreaField(
        "Reason for this change",
        validators=[
            DataRequired(
                message="Please provide a reason for this change.",
            ),
            Length(
                max=500,
                message="The reason must be 500 characters or fewer.",
            ),
        ],
        filters=[strip_string],
        render_kw={
            "maxlength": 500,
            "rows": 3,
            "placeholder": "Explain why this account is being activated or "
                           "deactivated.",
        },
    )

    submit = SubmitField("Confirm")
