from decimal import Decimal

from flask_wtf import FlaskForm
from sqlalchemy import select, func

from wtforms import (
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField, DecimalField, BooleanField,
)
from wtforms.validators import ValidationError, InputRequired

from web import db
from web.constants.currencies import BASE_CURRENCY
from web.forms.helpers.common import strip_string
from web.forms.helpers.numbers import range_validators, range_render_kw
from web.forms.helpers.strings import string_validators, string_render_kw
from web.models import LessonType, Package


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
        validators=string_validators(
            max_len=2000,
        ),
        render_kw={
            **string_render_kw(
                max_len=2000,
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


class LessonTypeDeleteForm(FlaskForm):
    """CSRF-protected form for lesson type deletion."""

    submit = SubmitField("Confirm")


class PackageForm(FlaskForm):
    """Create or update a package."""

    lesson_type_id = SelectField(
        "Lesson",
        coerce=int,
        choices=[],
        validators=[
            InputRequired(
                "Please select a lesson.",
            ),
        ],
    )

    name = StringField(
        "Package name",
        validators=string_validators(
            max_len=100,
            required=True,
            required_message="Please enter a package name.",
        ),
        render_kw=string_render_kw(
            max_len=100,
            required=True,
            required_message="Please enter a package name.",
            placeholder="e.g. 30 Minute Assessment",
        ),
        filters=[strip_string],
    )

    description = TextAreaField(
        "Description",
        validators=string_validators(
            max_len=2000,
        ),
        render_kw={
            **string_render_kw(
                max_len=2000,
                placeholder="Describe what this package is intended for.",
            ),
            "rows": 4,
        },
        filters=[strip_string],
    )

    display_label = StringField(
        "Package Label",
        validators=string_validators(
            max_len=80,
        ),
        render_kw=string_render_kw(
            max_len=80,
        ),
        filters=[strip_string],
    )

    recommended_pace = StringField(
        "Recommended Pace",
        validators=string_validators(
            max_len=100,
        ),
        render_kw=string_render_kw(
            max_len=100,
        ),
        filters=[strip_string],
    )

    ideal_for = StringField(
        "Target",
        validators=string_validators(
            max_len=200,
        ),
        render_kw=string_render_kw(
            max_len=200,
        ),
        filters=[strip_string],
    )

    lesson_count = IntegerField(
        "Lesson count",
        default=1,
        validators=range_validators(
            min_value=1,
            required=True,
            required_message="Please enter the lesson count.",
        ),
        render_kw=range_render_kw(
            min_value=1,
            step=1,
            required=True,
            required_message="Please enter the lesson count.",
            input_type="number",
        ),
    )

    price = DecimalField(
        f"Package Price ({BASE_CURRENCY})",
        default=Decimal("0.00"),
        validators=range_validators(
            min_value=Decimal("0.00"),
            max_value=Decimal("99999999.99"),
            required=True,
            required_message="Please enter the package price.",
        ),
        render_kw=range_render_kw(
            min_value=Decimal("0.00"),
            max_value=Decimal("99999999.99"),
            step=Decimal("0.01"),
            required=True,
            required_message="Please enter the package price.",
            input_type="number",
        ),
    )

    is_one_time = BooleanField(
        "One time acquisition",
    )

    submit = SubmitField("Save package")

    def __init__(self, *args, current_package: Package | None = None, **kwargs):
        super().__init__(*args, **kwargs)

        active_lesson_types = db.session.scalars(
            select(LessonType)
            .where(
                LessonType.is_active.is_(True),
            )
            .order_by(
                func.lower(LessonType.name),
                LessonType.id,
            ),
        ).all()

        choices = [
            (lesson_type.id, lesson_type.name)
            for lesson_type in active_lesson_types
        ]

        # Retain the current association when editing a package
        # whose lesson type has since been deactivated.
        if current_package is not None:
            current_lesson_type = db.session.get(
                LessonType,
                current_package.lesson_type_id,
            )

            if (
                    current_lesson_type is not None
                    and not current_lesson_type.is_active
            ):
                choices.append((
                    current_lesson_type.id,
                    f"{current_lesson_type.name} (Inactive)",
                ))

        self.lesson_type_id.choices = choices


class PackageStatusForm(FlaskForm):
    """CSRF-protected form for package status changes."""

    submit = SubmitField("Confirm")


class PackageDeleteForm(FlaskForm):
    """CSRF-protected form for package deletion."""

    submit = SubmitField("Confirm")


class TutorSettingsForm(FlaskForm):
    """CSRF-protected form for tutor settings."""

    submit = SubmitField("Save settings")