from flask_wtf import FlaskForm

from wtforms import (
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import ValidationError

from web.forms.helpers.common import strip_string
from web.forms.helpers.numbers import range_validators, range_render_kw
from web.forms.helpers.strings import string_validators, string_render_kw


class AdminStudentSearchForm(FlaskForm):
    class Meta:
        # This form is submitted through GET.
        # It must not require a CSRF token.
        csrf = False

    q = StringField(
        "Search students",
        validators=string_validators(
            max_len=500,
        ),
        render_kw=string_render_kw(
            max_len=500,
            placeholder="Name, email or phone number",
        ),
        filters=[strip_string],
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
        validators=string_validators(
            max_len=500,
            required=True,
            required_message="Please provide a reason for this change.",
        ),
        render_kw={
            **string_render_kw(
                max_len=500,
                required=True,
                required_message="Please provide a reason for this change.",
                placeholder="Explain why this account is being activated or "
                            "deactivated.",
            ),
            "rows": 3,
        },
        filters=[strip_string],
    )

    submit = SubmitField("Confirm")


class LessonTypeForm(FlaskForm):
    """Create or update a lesson type."""

    name = StringField(
        "Lesson type name",
        validators=string_validators(
            max_len=250,
            required=True,
            required_message="Please enter a lesson type name.",
        ),
        render_kw=string_render_kw(
            max_len=250,
            required=True,
            required_message="Please enter a lesson type name.",
            placeholder="e.g. General English",
        ),
        filters=[strip_string],
    )

    description = TextAreaField(
        "Description",
        validators=string_validators(),
        render_kw={
            **string_render_kw(
                placeholder="Describe what this lesson type is intended for.",
            ),
            "rows": 4,
        },
        filters=[strip_string],
    )

    duration_minutes = IntegerField(
        "Lesson duration (minutes)",
        default=60,
        validators=range_validators(
            min_value=1,
            required=True,
            required_message="Please enter the lesson duration.",
        ),
        render_kw=range_render_kw(
            min_value=1,
            step=1,
            required=True,
            required_message="Please enter the lesson duration.",
            input_type="number",
        ),
    )

    slot_interval_minutes = IntegerField(
        "Booking slot interval (minutes)",
        default=60,
        validators=range_validators(
            min_value=1,
            required=True,
            required_message="Please enter the booking slot interval.",
        ),
        render_kw=range_render_kw(
            min_value=1,
            step=1,
            required=True,
            required_message="Please enter the booking slot interval.",
            input_type="number",
        ),
    )

    submit = SubmitField("Save lesson type")

    def validate_duration_minutes(self, field):
        """Ensure the duration fits within the booking slot interval."""

        slot_interval = self.slot_interval_minutes.data

        if (
                field.data is not None
                and slot_interval is not None
                and field.data > slot_interval
        ):
            raise ValidationError(
                "Lesson duration cannot exceed the slot interval.",
            )


class LessonTypeStatusForm(FlaskForm):
    """CSRF-protected form for lesson type status changes."""

    submit = SubmitField("Confirm")
