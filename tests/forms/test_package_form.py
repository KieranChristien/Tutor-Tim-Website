import pytest
from werkzeug.datastructures import MultiDict

from web.forms.admin import PackageForm


def _package_form_data(lesson_type_id):
    return MultiDict({
        "lesson_type_id": str(lesson_type_id),
        "name": "Existing package",
        "description": "",
        "display_label": "STARTER",
        "ideal_for": "Beginners",
        "recommended_pace": "One lesson per week",
        "lesson_count": "5",
        "price": "500.00",
    })


def test_package_form_lists_active_lesson_types_alphabetically(
    lesson_type_factory,
):
    writing = lesson_type_factory(name="Writing")
    conversation = lesson_type_factory(name="Conversation")
    grammar = lesson_type_factory(name="Grammar", is_active=False)

    form = PackageForm()

    assert form.lesson_type_id.choices == [
        (conversation.id, "Conversation"),
        (writing.id, "Writing"),
    ]

    assert grammar.id not in [
        choice[0]
        for choice in form.lesson_type_id.choices
    ]


def test_package_form_includes_existing_inactive_lesson_type(
    package_factory,
    lesson_type_factory,
):
    inactive_type = lesson_type_factory(
        name="Old English",
        is_active=False,
    )
    package = package_factory(lesson_type=inactive_type)

    form = PackageForm(
        obj=package,
        current_package=package,
    )

    assert (
               inactive_type.id,
               "Old English (Inactive)",
           ) in form.lesson_type_id.choices

    assert form.lesson_type_id.data == inactive_type.id


def test_package_form_accepts_retaining_existing_inactive_lesson_type(
    package_factory,
    lesson_type_factory,
):
    inactive_type = lesson_type_factory(is_active=False)
    package = package_factory(lesson_type=inactive_type)

    form = PackageForm(
        formdata=_package_form_data(inactive_type.id),
        current_package=package,
    )

    assert form.validate(), form.errors


def test_package_form_rejects_a_different_inactive_lesson_type(
    package_factory,
    lesson_type_factory,
):
    active_type = lesson_type_factory(is_active=True)
    inactive_type = lesson_type_factory(is_active=False)
    package = package_factory(lesson_type=active_type)

    form = PackageForm(
        formdata=_package_form_data(inactive_type.id),
        current_package=package,
    )

    assert not form.validate()
    assert form.lesson_type_id.errors


def test_package_form_accepts_empty_optional_metadata(
    lesson_type_factory,
):
    lesson_type = lesson_type_factory()

    data = _package_form_data(lesson_type.id)

    data["display_label"] = ""
    data["ideal_for"] = ""
    data["recommended_pace"] = ""

    form = PackageForm(
        formdata=data,
    )

    assert form.validate(), form.errors


def test_package_form_defaults_one_time_to_false(
    lesson_type_factory,
):
    lesson_type = lesson_type_factory()

    form = PackageForm(
        formdata=_package_form_data(lesson_type.id),
    )

    assert form.validate(), form.errors
    assert form.is_one_time.data is False


def test_package_form_accepts_one_time_checkbox(
    lesson_type_factory,
):
    lesson_type = lesson_type_factory()

    data = _package_form_data(lesson_type.id)
    data["is_one_time"] = "y"

    form = PackageForm(
        formdata=data,
    )

    assert form.validate(), form.errors
    assert form.is_one_time.data is True


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("display_label", "x" * 81),
        ("ideal_for", "x" * 201),
        ("recommended_pace", "x" * 101),
    ],
)
def test_package_form_rejects_oversized_metadata(
    lesson_type_factory,
    field,
    invalid_value,
):
    lesson_type = lesson_type_factory()

    data = _package_form_data(lesson_type.id)
    data[field] = invalid_value

    form = PackageForm(
        formdata=data,
    )

    assert not form.validate()
    assert field in form.errors
