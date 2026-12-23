from decimal import Decimal

import pytest
from sqlalchemy import select

from tests.support.users import make_verified_user

from web import db
from web.constants.currencies import BASE_CURRENCY
from web.models.audit_log import AuditLog
from web.models.package import StudentPackageStatus, Package
from web.models.user import User, UserRole
from web.services.admin.packages import (
    PackageLessonTypeAvailabilityError,
    PackageLessonTypeNotFoundError,
    PackageNameConflictError,
    PackageNotFoundError,
    PackageUnchangedError,
    create_package,
    list_packages,
    set_package_active,
    update_package, delete_package, PackageActiveError, PackageRelationshipError,
)


def _make_admin(user_factory):
    return make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )


def _get_package_audit(action, package):
    return db.session.scalar(
        select(AuditLog).where(
            AuditLog.action == action,
            AuditLog.entity_type == "package",
            AuditLog.entity_id == str(package.id),
        ),
    )


# ==================================================
# LISTING
# ==================================================


def test_list_packages_returns_packages_in_expected_order(
    package_factory,
    lesson_type_factory,
):
    lesson_type = lesson_type_factory(name="English")

    package_factory(
        name="Writing",
        lesson_type=lesson_type,
    )
    package_factory(
        name="Conversation",
        lesson_type=lesson_type,
    )
    package_factory(
        name="Grammar",
        lesson_type=lesson_type,
        is_active=False,
    )

    items = list_packages()

    assert [item.package.name for item in items] == [
        "Conversation",
        "Grammar",
        "Writing",
    ]

    assert all(
        item.has_student_packages is False
            for item in items
    )


def test_list_packages_identifies_existing_student_packages(
    package_factory,
    student_package_factory,
):
    package_without_students = package_factory(
        name="Available package",
        is_active=False,
    )
    package_with_students = package_factory(
        name="Previously purchased package",
        is_active=False,
    )

    student_package_factory(
        package=package_with_students,
    )

    items = list_packages()

    items_by_package_id = {
        item.package.id: item
        for item in items
    }

    assert (
            items_by_package_id[
                package_without_students.id
            ].has_student_packages
            is False
    )

    assert (
            items_by_package_id[
                package_with_students.id
            ].has_student_packages
            is True
    )


# ==================================================
# CREATION
# ==================================================

def test_create_package_normalises_values_and_records_audit(
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(name="English")

    package = create_package(
        lesson_type_id=lesson_type.id,
        name="  English Starter  ",
        description="  Five introductory lessons.  ",
        display_label=" Starter course ",
        ideal_for=" Starting out ",
        recommended_pace=" 1 week, flexible ",
        lesson_count=5,
        price=Decimal("250.00"),
        is_one_time=False,
        actor=admin,
    )

    assert package.id is not None
    assert package.lesson_type_id == lesson_type.id
    assert package.name == "English Starter"
    assert package.description == "Five introductory lessons."
    assert package.display_label == "STARTER COURSE"
    assert package.ideal_for == "Starting out"
    assert package.recommended_pace == "1 week, flexible"
    assert package.lesson_count == 5
    assert package.price == Decimal("250.00")
    assert package.currency == BASE_CURRENCY
    assert package.is_one_time is False
    assert package.is_active is True

    audit = _get_package_audit("package.created", package)

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert audit.new_values == {
        "lesson_type_id": lesson_type.id,
        "name": "English Starter",
        "description": "Five introductory lessons.",
        "display_label": "STARTER COURSE",
        "ideal_for": "Starting out",
        "recommended_pace": "1 week, flexible",
        "lesson_count": 5,
        "price": "250.00",
        "currency": BASE_CURRENCY,
        "is_one_time": False,
        "is_active": True,
    }


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  Speaking practice.  ", "Speaking practice."),
    ],
)
def test_create_package_normalises_optional_description(
    user_factory,
    lesson_type_factory,
    description,
    expected,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    package = create_package(
        lesson_type_id=lesson_type.id,
        name="Conversation",
        description=description,
        display_label=None,
        ideal_for=None,
        recommended_pace=None,
        lesson_count=1,
        price=Decimal("100.00"),
        is_one_time=False,
        actor=admin,
    )

    assert package.description == expected


@pytest.mark.parametrize(
    ("display_label", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  pay-as-you-go  ", "PAY-AS-YOU-GO"),
    ],
)
def test_create_package_normalises_optional_display_label(
    user_factory,
    lesson_type_factory,
    display_label,
    expected,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    package = create_package(
        lesson_type_id=lesson_type.id,
        name="Conversation",
        description=None,
        display_label=display_label,
        ideal_for=None,
        recommended_pace=None,
        lesson_count=1,
        price=Decimal("100.00"),
        is_one_time=False,
        actor=admin,
    )

    assert package.display_label == expected


@pytest.mark.parametrize(
    ("ideal_for", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  One specific need  ", "One specific need"),
    ],
)
def test_create_package_normalises_optional_ideal_for(
    user_factory,
    lesson_type_factory,
    ideal_for,
    expected,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    package = create_package(
        lesson_type_id=lesson_type.id,
        name="Conversation",
        description=None,
        display_label=None,
        ideal_for=ideal_for,
        recommended_pace=None,
        lesson_count=1,
        price=Decimal("100.00"),
        is_one_time=False,
        actor=admin,
    )

    assert package.ideal_for == expected


@pytest.mark.parametrize(
    ("recommended_pace", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  4 weeks, flexible  ", "4 weeks, flexible"),
    ],
)
def test_create_package_normalises_optional_recommended_pace(
    user_factory,
    lesson_type_factory,
    recommended_pace,
    expected,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    package = create_package(
        lesson_type_id=lesson_type.id,
        name="Conversation",
        description=None,
        display_label=None,
        ideal_for=None,
        recommended_pace=recommended_pace,
        lesson_count=1,
        price=Decimal("100.00"),
        is_one_time=False,
        actor=admin,
    )

    assert package.recommended_pace == expected


def test_create_package_rejects_duplicate_name(
    user_factory,
    lesson_type_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()
    package_factory(name="Conversation")

    with pytest.raises(PackageNameConflictError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=admin,
        )


def test_create_package_rejects_inactive_lesson_type(
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory(is_active=False)

    with pytest.raises(PackageLessonTypeAvailabilityError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=admin,
        )


def test_create_package_rejects_missing_lesson_type(user_factory):
    admin = _make_admin(user_factory)

    with pytest.raises(PackageLessonTypeNotFoundError):
        create_package(
            lesson_type_id=999999,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=admin,
        )


@pytest.mark.parametrize(
    "name",
    ["", "   ", None, 123, "x" * 101],
)
def test_create_package_rejects_invalid_name(
    user_factory,
    lesson_type_factory,
    name,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    with pytest.raises(ValueError):
        create_package(
            lesson_type_id=lesson_type.id,
            name=name,
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=admin,
        )


@pytest.mark.parametrize(
    "lesson_count",
    [0, -1, True, 1.5, "5"],
)
def test_create_package_rejects_invalid_lesson_count(
    user_factory,
    lesson_type_factory,
    lesson_count,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    with pytest.raises(ValueError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=lesson_count,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=admin,
        )


@pytest.mark.parametrize(
    "price",
    [
        Decimal("-0.01"),
        Decimal("100000000"),
        Decimal("1.001"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_create_package_rejects_invalid_price(
    user_factory,
    lesson_type_factory,
    price,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    with pytest.raises(ValueError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=price,
            is_one_time=False,
            actor=admin,
        )


@pytest.mark.parametrize(
    "is_one_time",
    [0, 1, "True", "False"],
)
def test_create_package_rejects_invalid_is_one_time(
    user_factory,
    lesson_type_factory,
    is_one_time,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    with pytest.raises(ValueError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=is_one_time,
            actor=admin,
        )


def test_create_package_rejects_non_decimal_price(
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    with pytest.raises(ValueError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=100,
            is_one_time=False,
            actor=admin,
        )


def test_create_package_rejects_non_admin(user_factory, lesson_type_factory):
    student = user_factory()
    lesson_type = lesson_type_factory()

    with pytest.raises(PermissionError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=student,
        )


def test_create_package_rejects_missing_actor(lesson_type_factory):
    lesson_type = lesson_type_factory()

    with pytest.raises(PermissionError):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=None,
        )


def test_create_package_requires_persisted_admin(lesson_type_factory):
    admin = User(role=UserRole.ADMIN)
    lesson_type = lesson_type_factory()

    with pytest.raises(ValueError, match="persisted administrator"):
        create_package(
            lesson_type_id=lesson_type.id,
            name="Conversation",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=1,
            price=Decimal("100.00"),
            is_one_time=False,
            actor=admin,
        )


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("display_label", "x" * 81),
        ("ideal_for", "x" * 201),
        ("recommended_pace", "x" * 101),
    ],
)
def test_create_package_rejects_oversized_metadata(
    user_factory,
    lesson_type_factory,
    field,
    invalid_value,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    values = {
        "lesson_type_id": lesson_type.id,
        "name": "Metadata test package",
        "description": None,
        "display_label": None,
        "ideal_for": None,
        "recommended_pace": None,
        "lesson_count": 5,
        "price": Decimal("500.00"),
        "is_one_time": False,
    }

    values[field] = invalid_value

    with pytest.raises(ValueError):
        create_package(
            **values,
            actor=admin,
        )


# ==================================================
# UPDATING
# ==================================================

def test_update_package_updates_values_and_records_audit(
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(name="Starter", lesson_count=5)

    updated = update_package(
        package.id,
        lesson_type_id=package.lesson_type_id,
        name="  Advanced  ",
        description="  Advanced lessons.  ",
        display_label="  Advanced  ",
        ideal_for="  High stakes work  ",
        recommended_pace="  6 weeks, flexible  ",
        lesson_count=10,
        price=Decimal("750.00"),
        is_one_time=True,
        actor=admin,
    )

    assert updated.name == "Advanced"
    assert updated.description == "Advanced lessons."
    assert updated.display_label == "ADVANCED"
    assert updated.ideal_for == "High stakes work"
    assert updated.recommended_pace == "6 weeks, flexible"
    assert updated.lesson_count == 10
    assert updated.price == Decimal("750.00")
    assert updated.is_one_time == True

    audit = _get_package_audit("package.updated", package)

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert audit.old_values["name"] == "Starter"
    assert audit.old_values["display_label"] is None
    assert audit.old_values["ideal_for"] is None
    assert audit.old_values["recommended_pace"] is None
    assert audit.old_values["lesson_count"] == 5
    assert audit.old_values["price"] == "500.00"
    assert audit.old_values["is_one_time"] == False
    assert audit.new_values["name"] == "Advanced"
    assert audit.new_values["display_label"] == "ADVANCED"
    assert audit.new_values["ideal_for"] == "High stakes work"
    assert audit.new_values["recommended_pace"] == "6 weeks, flexible"
    assert audit.new_values["lesson_count"] == 10
    assert audit.new_values["price"] == "750.00"
    assert audit.new_values["is_one_time"] == True


def test_update_package_allows_changing_lesson_type_after_acquisition(
    user_factory,
    package_factory,
    lesson_type_factory,
    student_package_factory,
):
    admin = _make_admin(user_factory)
    old_lesson_type = lesson_type_factory(name="English")
    new_lesson_type = lesson_type_factory(name="Mathematics")

    package = package_factory(
        lesson_type=old_lesson_type,
        lesson_count=5,
        price=Decimal("500.00"),
    )

    acquired = student_package_factory(
        package=package,
        credits_granted=5,
        credits_remaining=3,
        price_paid=Decimal("500.00"),
        currency=BASE_CURRENCY,
        status=StudentPackageStatus.ACTIVE,
    )

    update_package(
        package.id,
        lesson_type_id=new_lesson_type.id,
        name="Mathematics Starter",
        description=None,
        display_label=None,
        ideal_for=None,
        recommended_pace=None,
        lesson_count=10,
        price=Decimal("750.00"),
        is_one_time=False,
        actor=admin,
    )

    db.session.refresh(acquired)
    db.session.refresh(package)

    # The catalogue package now has the new configuration.
    assert package.lesson_type_id == new_lesson_type.id
    assert package.lesson_count == 10
    assert package.price == Decimal("750.00")

    # The student's original acquisition remains unchanged.
    assert acquired.package_id == package.id
    assert acquired.lesson_type_id == old_lesson_type.id
    assert acquired.credits_granted == 5
    assert acquired.credits_remaining == 3
    assert acquired.price_paid == Decimal("500.00")
    assert acquired.currency == BASE_CURRENCY


def test_update_package_allows_retaining_inactive_current_lesson_type(
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory()

    package.lesson_type.is_active = False
    db.session.flush()

    updated = update_package(
        package.id,
        lesson_type_id=package.lesson_type_id,
        name="Updated package",
        description=None,
        display_label=None,
        ideal_for=None,
        recommended_pace=None,
        lesson_count=5,
        price=Decimal("500.00"),
        is_one_time=False,
        actor=admin,
    )

    assert updated.lesson_type_id == package.lesson_type_id
    assert updated.name == "Updated package"


def test_update_package_rejects_assigning_different_inactive_lesson_type(
    user_factory,
    package_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory()
    inactive_type = lesson_type_factory(is_active=False)

    with pytest.raises(PackageLessonTypeAvailabilityError):
        update_package(
            package.id,
            lesson_type_id=inactive_type.id,
            name="Updated package",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=5,
            price=Decimal("500.00"),
            is_one_time=False,
            actor=admin,
        )


def test_update_package_rejects_duplicate_name(
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(name="Starter")
    package_factory(name="Advanced")

    with pytest.raises(PackageNameConflictError):
        update_package(
            package.id,
            lesson_type_id=package.lesson_type_id,
            name="Advanced",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=5,
            price=Decimal("500.00"),
            is_one_time=False,
            actor=admin,
        )


def test_update_package_rejects_unchanged_values(
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory()

    with pytest.raises(PackageUnchangedError):
        update_package(
            package.id,
            lesson_type_id=package.lesson_type_id,
            name=package.name,
            description=package.description,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=package.lesson_count,
            price=package.price,
            is_one_time=False,
            actor=admin,
        )


def test_update_package_rejects_missing_package(user_factory):
    admin = _make_admin(user_factory)

    with pytest.raises(PackageNotFoundError):
        update_package(
            999999,
            lesson_type_id=1,
            name="Updated package",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=5,
            price=Decimal("500.00"),
            is_one_time=False,
            actor=admin,
        )


@pytest.mark.parametrize(
    "package_id",
    [0, -1, True, 1.5, "1", None],
)
def test_update_package_rejects_invalid_package_id(
    user_factory,
    package_id,
):
    admin = _make_admin(user_factory)

    with pytest.raises(ValueError):
        update_package(
            package_id,
            lesson_type_id=1,
            name="Updated package",
            description=None,
            display_label=None,
            ideal_for=None,
            recommended_pace=None,
            lesson_count=5,
            price=Decimal("500.00"),
            is_one_time=False,
            actor=admin,
        )


@pytest.mark.parametrize(
    "is_one_time",
    [0, 1, "true", "false"],
)
def test_update_package_rejects_non_boolean_one_time_value(
    user_factory,
    package_factory,
    is_one_time,
):
    admin = _make_admin(user_factory)
    package = package_factory()

    with pytest.raises(ValueError):
        update_package(
            package.id,
            lesson_type_id=package.lesson_type_id,
            name="Updated package",
            description=package.description,
            display_label=package.display_label,
            ideal_for=package.ideal_for,
            recommended_pace=package.recommended_pace,
            lesson_count=package.lesson_count,
            price=package.price,
            is_one_time=is_one_time,
            actor=admin,
        )


@pytest.mark.parametrize(
    ("field", "new_value"),
    [
        ("display_label", "FEATURED"),
        ("ideal_for", "Advanced learners"),
        ("recommended_pace", "Six weeks, flexible"),
        ("is_one_time", True),
    ],
)
def test_update_package_recognises_individual_new_field_changes(
    user_factory,
    package_factory,
    field,
    new_value,
):
    admin = _make_admin(user_factory)
    package = package_factory()

    values = {
        "lesson_type_id": package.lesson_type_id,
        "name": package.name,
        "description": package.description,
        "display_label": package.display_label,
        "ideal_for": package.ideal_for,
        "recommended_pace": package.recommended_pace,
        "lesson_count": package.lesson_count,
        "price": package.price,
        "is_one_time": package.is_one_time,
    }

    values[field] = new_value

    updated = update_package(
        package.id,
        **values,
        actor=admin,
    )

    assert getattr(updated, field) == new_value

    audit = _get_package_audit(
        "package.updated",
        package,
    )

    assert audit is not None
    assert audit.old_values[field] != audit.new_values[field]


# ==================================================
# ACTIVATION AND DEACTIVATION
# ==================================================

@pytest.mark.parametrize(
    ("old_status", "new_status", "action"),
    [
        (True, False, "package.deactivated"),
        (False, True, "package.activated"),
    ],
)
def test_set_package_active_updates_status_and_records_audit(
    user_factory,
    package_factory,
    old_status,
    new_status,
    action,
):
    admin = _make_admin(user_factory)
    package = package_factory(is_active=old_status)

    updated = set_package_active(
        package.id,
        is_active=new_status,
        actor=admin,
    )

    assert updated.is_active is new_status

    audit = _get_package_audit(action, package)

    assert audit is not None
    assert audit.actor_user_id == admin.id
    assert audit.old_values == {"is_active": old_status}
    assert audit.new_values == {"is_active": new_status}


def test_set_package_active_rejects_activation_for_inactive_lesson_type(
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(is_active=False)

    package.lesson_type.is_active = False
    db.session.flush()

    with pytest.raises(PackageLessonTypeAvailabilityError):
        set_package_active(
            package.id,
            is_active=True,
            actor=admin,
        )


def test_set_package_active_rejects_unchanged_status(
    user_factory,
    package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(is_active=True)

    with pytest.raises(PackageUnchangedError):
        set_package_active(
            package.id,
            is_active=True,
            actor=admin,
        )


@pytest.mark.parametrize(
    "is_active",
    [1, 0, "true", None],
)
def test_set_package_active_rejects_non_boolean_status(
    user_factory,
    package_factory,
    is_active,
):
    admin = _make_admin(user_factory)
    package = package_factory()

    with pytest.raises(ValueError):
        set_package_active(
            package.id,
            is_active=is_active,
            actor=admin,
        )


# ==================================================
# DELETION
# ==================================================


def test_delete_package_deletes_unused_inactive_package(
    user_factory,
    package_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    package = package_factory(
        is_active=False,
    )

    package_id = package.id

    deleted_id = delete_package(
        package_id,
        actor=admin,
    )

    assert deleted_id == package_id

    assert db.session.get(
        Package,
        package_id,
    ) is None

    assert _get_package_audit(
        "package.deleted",
        package,
    ) is not None


def test_delete_package_rejects_active_package(
    user_factory,
    package_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    package = package_factory(
        is_active=True,
    )

    with pytest.raises(PackageActiveError):
        delete_package(
            package.id,
            actor=admin,
        )

    assert db.session.get(
        Package,
        package.id,
    ) is not None


def test_delete_package_rejects_existing_student_packages(
    user_factory,
    package_factory,
    student_package_factory,
):
    admin = make_verified_user(
        user_factory,
        role=UserRole.ADMIN,
    )

    package = package_factory(
        is_active=False,
    )

    student_package_factory(
        package=package,
    )

    with pytest.raises(PackageRelationshipError):
        delete_package(
            package.id,
            actor=admin,
        )

    assert db.session.get(
        Package,
        package.id,
    ) is not None


# ==================================================
# TRANSACTION OWNERSHIP
# ==================================================

def test_create_package_does_not_commit_caller_transaction(
    user_factory,
    lesson_type_factory,
):
    admin = _make_admin(user_factory)
    lesson_type = lesson_type_factory()

    package = create_package(
        lesson_type_id=lesson_type.id,
        name="Transactional package",
        description=None,
        display_label=None,
        ideal_for=None,
        recommended_pace=None,
        lesson_count=5,
        price=Decimal("500.00"),
        is_one_time=False,
        actor=admin,
    )
    package_id = package.id

    db.session.rollback()

    assert db.session.get(Package, package_id) is None
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "package.created",
            AuditLog.entity_id == str(package_id),
        ),
    ) is None


def test_deactivating_package_preserves_student_acquisitions(
    user_factory,
    package_factory,
    student_package_factory,
):
    admin = _make_admin(user_factory)
    package = package_factory(is_active=True)

    acquisition = student_package_factory(
        package=package,
        credits_granted=5,
        credits_remaining=3,
        status=StudentPackageStatus.ACTIVE,
    )

    set_package_active(
        package.id,
        is_active=False,
        actor=admin,
    )

    db.session.refresh(package)
    db.session.refresh(acquisition)

    assert package.is_active is False
    assert acquisition.package_id == package.id
    assert acquisition.credits_granted == 5
    assert acquisition.credits_remaining == 3
    assert acquisition.status == StudentPackageStatus.ACTIVE
