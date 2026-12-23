from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import contains_eager

from web import db
from web.constants.currencies import BASE_CURRENCY
from web.models import LessonType, Package

from web.models.user import User
from web.services.admin.common import _validate_admin

from web.services.audit import record_user_audit_event


@dataclass(frozen=True, slots=True)
class PackageListItem:
    """Package data required by the administrator listing."""

    package: Package
    has_student_packages: bool


class PackageError(Exception):
    """Base exception for package administration."""


class PackageActiveError(PackageError):
    """The package must be inactive."""


class PackageConcurrentUpdateError(PackageError):
    """The package changed while an administrative operation was running."""


class PackageLessonTypeAvailabilityError(PackageError):
    """The associated lesson type is not available."""


class PackageLessonTypeNotFoundError(PackageError):
    """The associated lesson type does not exist."""


class PackageNameConflictError(PackageError):
    """Another package already uses the requested name."""


class PackageNotFoundError(PackageError):
    """The requested package does not exist."""


class PackageRelationshipError(PackageError):
    """The package has existing student-package relationships."""


class PackageUnchangedError(PackageError):
    """The requested change would not change the package."""


def _lock_lesson_type(lesson_type_id: int) -> LessonType:
    """Retrieve and lock a lesson type without checking its status."""

    if (
            not isinstance(lesson_type_id, int)
            or isinstance(lesson_type_id, bool)
            or lesson_type_id <= 0
    ):
        raise ValueError(
            "lesson_type_id must be a positive integer.",
        )

    lesson_type = db.session.scalar(
        select(LessonType).where(
            LessonType.id == lesson_type_id,
        ).with_for_update().execution_options(
            populate_existing=True,
        ),
    )

    if lesson_type is None:
        raise PackageLessonTypeNotFoundError(
            "The requested lesson type could not be found.",
        )

    return lesson_type


def _validate_lesson_type(lesson_type_id: int) -> LessonType:
    """Validate and retrieve an active lesson type."""

    lesson_type = _lock_lesson_type(lesson_type_id)

    if not lesson_type.is_active:
        raise PackageLessonTypeAvailabilityError(
            "Packages cannot be assigned to inactive lesson types.",
        )

    return lesson_type


def _validate_name(name: str) -> str:
    """Validate and normalise a package name."""

    if not isinstance(name, str):
        raise ValueError("The package name must be a string.")

    name = name.strip()

    if not name:
        raise ValueError("A package name is required.")

    if len(name) > 100:
        raise ValueError(
            "The package name must be 100 characters or fewer.",
        )

    return name


def _validate_description(description: str | None) -> str | None:
    """Normalise an optional package description."""

    if description is None:
        return None

    if not isinstance(description, str):
        raise ValueError(
            "The package description must be a string.",
        )

    description = description.strip()

    if len(description) > 2000:
        raise ValueError(
            "The package description must be 2000 characters or fewer.",
        )

    return description or None


def _validate_display_label(display_label: str | None) -> str | None:
    """Normalise an optional package display label."""

    if display_label is None:
        return None

    if not isinstance(display_label, str):
        raise ValueError(
            "The package display_label must be a string.",
        )

    display_label = display_label.strip().upper()

    if len(display_label) > 80:
        raise ValueError(
            "The package display_label must be 80 characters or fewer.",
        )

    return display_label or None


def _validate_ideal_for(ideal_for: str | None) -> str | None:
    """Normalise an optional package ideal for."""

    if ideal_for is None:
        return None

    if not isinstance(ideal_for, str):
        raise ValueError(
            "The package ideal_for must be a string.",
        )

    ideal_for = ideal_for.strip()

    if len(ideal_for) > 200:
        raise ValueError(
            "The package ideal_for must be 200 characters or fewer.",
        )

    return ideal_for or None


def _validate_recommended_pace(recommended_pace: str | None) -> str | None:
    """Normalise an optional package recommended pace."""

    if recommended_pace is None:
        return None

    if not isinstance(recommended_pace, str):
        raise ValueError(
            "The package recommended_pace must be a string.",
        )

    recommended_pace = recommended_pace.strip()

    if len(recommended_pace) > 100:
        raise ValueError(
            "The package recommended_pace must be 100 characters or fewer.",
        )

    return recommended_pace or None


def _validate_lesson_count(lesson_count: int) -> None:
    """Validate package lesson count."""

    if (
            not isinstance(lesson_count, int)
            or isinstance(lesson_count, bool)
    ):
        raise ValueError(
            "The package lesson_count must be an integer.",
        )

    if lesson_count <= 0:
        raise ValueError(
            "The package lesson_count must be greater than zero.",
        )


def _validate_price(price: Decimal) -> Decimal:
    """Validate package price."""

    if not isinstance(price, Decimal):
        raise ValueError(
            "The package price must be a decimal.",
        )

    if not price.is_finite():
        raise ValueError(
            "The package price must be finite.",
        )

    if price < 0:
        raise ValueError(
            "The package price cannot be negative.",
        )

    if price >= Decimal("100000000"):
        raise ValueError(
            "The package price exceeds the maximum supported amount.",
        )

    try:
        normalised_price = price.quantize(
            Decimal("0.01"),
        )
    except InvalidOperation as exc:
        raise ValueError(
            "The package price has an invalid precision.",
        ) from exc

    if normalised_price != price:
        raise ValueError(
            "The package price cannot have more than two decimal places.",
        )

    return normalised_price


def _validate_package_id(package_id: int) -> None:
    """Validate package id."""

    if (
            not isinstance(package_id, int)
            or isinstance(package_id, bool)
            or package_id <= 0
    ):
        raise ValueError(
            "package_id must be a positive integer.",
        )


def _get_package(
    package_id: int,
    *,
    lock: bool = False,
) -> Package:
    """Retrieve a package, optionally locking its database row."""

    _validate_package_id(package_id)

    query = select(Package).where(
        Package.id == package_id,
    )

    if lock:
        query = query.with_for_update().execution_options(
            populate_existing=True,
        )

    package = db.session.scalar(query)

    if package is None:
        raise PackageNotFoundError(
            "The requested package could not be found.",
        )

    return package


def _validate_unique_name(
    name: str,
    *,
    exclude_id: int | None = None,
) -> None:
    """Check whether another package already uses this name."""

    query = select(Package.id).where(
        Package.name == name,
    )

    if exclude_id is not None:
        query = query.where(
            Package.id != exclude_id,
        )

    if db.session.scalar(query) is not None:
        raise PackageNameConflictError(
            "A package with this name already exists.",
        )


def list_packages() -> list[PackageListItem]:
    """Return packages in alphabetical order."""

    statement = (
        select(
            Package,
            Package.student_packages.any().label(
                "has_student_packages",
            ),
        )
        .join(Package.lesson_type)
        .options(
            contains_eager(Package.lesson_type),
        )
        .order_by(
            LessonType.name.asc(),
            Package.price.asc(),
            Package.name.asc(),
            Package.id.asc(),
        )
    )

    rows = db.session.execute(statement).all()

    return [
        PackageListItem(
            package=package,
            has_student_packages=bool(has_student_packages),
        )
        for package, has_student_packages in rows
    ]


def create_package(
    *,
    lesson_type_id: int,
    name: str,
    description: str | None,
    display_label: str | None,
    ideal_for: str | None,
    recommended_pace: str | None,
    lesson_count: int,
    price: Decimal,
    is_one_time: bool,
    actor: User,
) -> Package:
    """
    Create a package and record the administrator action.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)

    _validate_lesson_type(lesson_type_id)
    name = _validate_name(name)
    description = _validate_description(description)
    display_label = _validate_display_label(display_label)
    ideal_for = _validate_ideal_for(ideal_for)
    recommended_pace = _validate_recommended_pace(recommended_pace)
    _validate_lesson_count(lesson_count)
    price = _validate_price(price)

    if not isinstance(is_one_time, bool):
        raise ValueError("is_one_time must be a boolean.")

    _validate_unique_name(name)

    package = Package(
        lesson_type_id=lesson_type_id,
        name=name,
        description=description,
        display_label=display_label,
        ideal_for=ideal_for,
        recommended_pace=recommended_pace,
        lesson_count=lesson_count,
        price=price,
        currency=BASE_CURRENCY,
        is_one_time=is_one_time,
        is_active=True,
    )

    db.session.add(package)

    # The audit event needs the generated package ID.
    # This flush does not commit the transaction.
    db.session.flush()

    record_user_audit_event(
        actor=actor,
        action="package.created",
        entity_type="package",
        entity_id=package.id,
        new_values={
            "lesson_type_id": lesson_type_id,
            "name": name,
            "description": description,
            "display_label": display_label,
            "ideal_for": ideal_for,
            "recommended_pace": recommended_pace,
            "lesson_count": lesson_count,
            "currency": BASE_CURRENCY,
            "price": str(price),
            "is_one_time": is_one_time,
            "is_active": True,
        },
    )

    return package


def update_package(
    package_id: int,
    *,
    lesson_type_id: int,
    name: str,
    description: str | None,
    display_label: str | None,
    ideal_for: str | None,
    recommended_pace: str | None,
    lesson_count: int,
    price: Decimal,
    is_one_time: bool,
    actor: User,
) -> Package:
    """
    Update a package and record the administrator action.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)

    _validate_package_id(package_id)

    current_lesson_type_id = db.session.scalar(
        select(Package.lesson_type_id).where(
            Package.id == package_id,
        ),
    )

    if current_lesson_type_id is None:
        raise PackageNotFoundError(
            "The requested package could not be found.",
        )

    if lesson_type_id == current_lesson_type_id:
        _lock_lesson_type(current_lesson_type_id)
    else:
        _validate_lesson_type(lesson_type_id)

    package = _get_package(
        package_id,
        lock=True,
    )

    if package.lesson_type_id != current_lesson_type_id:
        raise PackageConcurrentUpdateError(
            "The package's lesson type changed during this operation. "
            "Please try again.",
        )

    name = _validate_name(name)
    description = _validate_description(description)
    display_label = _validate_display_label(display_label)
    ideal_for = _validate_ideal_for(ideal_for)
    recommended_pace = _validate_recommended_pace(recommended_pace)
    _validate_lesson_count(lesson_count)
    price = _validate_price(price)

    if not isinstance(is_one_time, bool):
        raise ValueError("is_one_time must be a boolean.")

    _validate_unique_name(
        name,
        exclude_id=package.id,
    )

    old_values = {
        "lesson_type_id": package.lesson_type_id,
        "name": package.name,
        "description": package.description,
        "display_label": package.display_label,
        "ideal_for": package.ideal_for,
        "recommended_pace": package.recommended_pace,
        "lesson_count": package.lesson_count,
        "currency": package.currency,
        "price": str(package.price),
        "is_one_time": package.is_one_time,
    }

    new_values = {
        "lesson_type_id": lesson_type_id,
        "name": name,
        "description": description,
        "display_label": display_label,
        "ideal_for": ideal_for,
        "recommended_pace": recommended_pace,
        "lesson_count": lesson_count,
        "currency": package.currency,
        "price": str(price),
        "is_one_time": is_one_time,
    }

    if old_values == new_values:
        raise PackageUnchangedError(
            "The package has not been changed.",
        )

    package.lesson_type_id = lesson_type_id
    package.name = name
    package.description = description
    package.display_label = display_label
    package.ideal_for = ideal_for
    package.recommended_pace = recommended_pace
    package.lesson_count = lesson_count
    package.price = price
    package.is_one_time = is_one_time

    record_user_audit_event(
        actor=actor,
        action="package.updated",
        entity_type="package",
        entity_id=package.id,
        old_values=old_values,
        new_values=new_values,
    )

    db.session.flush()

    return package


def set_package_active(
    package_id: int,
    *,
    is_active: bool,
    actor: User,
) -> Package:
    """
    Activate or deactivate a package.

    Existing student packages are preserved.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)

    _validate_package_id(package_id)

    if not isinstance(is_active, bool):
        raise ValueError("is_active must be a boolean.")

    # First, retrieve the package's lesson type ID without acquiring a package row lock.
    lesson_type_id = db.session.scalar(
        select(Package.lesson_type_id).where(
            Package.id == package_id,
        ),
    )

    if lesson_type_id is None:
        raise PackageNotFoundError(
            "The requested package could not be found.",
        )

    # Always acquire the lesson type lock first.
    lesson_type = _lock_lesson_type(
        lesson_type_id,
    )

    # Acquire the package lock second.
    package = _get_package(
        package_id,
        lock=True,
    )

    # Another transaction might have changed the package's lesson type after our
    # preliminary lookup.
    if package.lesson_type_id != lesson_type_id:
        raise PackageConcurrentUpdateError(
            "The package's lesson type changed during this operation. Please try "
            "again.",
        )

    # Activation requires an active lesson type.
    if is_active and not lesson_type.is_active:
        raise PackageLessonTypeAvailabilityError(
            "Packages cannot be activated for inactive lesson types.",
        )

    # Check the current status only after acquiring both locks.
    if package.is_active == is_active:
        raise PackageUnchangedError(
            "The package already has the requested status.",
        )

    old_status = package.is_active
    package.is_active = is_active

    record_user_audit_event(
        actor=actor,
        action=(
            "package.activated"
            if is_active
            else "package.deactivated"
        ),
        entity_type="package",
        entity_id=package.id,
        old_values={
            "is_active": old_status,
        },
        new_values={
            "is_active": is_active,
        },
    )

    db.session.flush()

    return package


def delete_package(
    package_id: int,
    *,
    actor: User,
) -> int:
    """
    Delete an unused, inactive package.

    Packages with existing student packages cannot be deleted.

    The caller owns the transaction.
    This function never commits.
    """

    _validate_admin(actor)
    _validate_package_id(package_id)

    # First, retrieve the package's lesson type ID without acquiring a package row lock.
    lesson_type_id = db.session.scalar(
        select(Package.lesson_type_id).where(
            Package.id == package_id,
        ),
    )

    if lesson_type_id is None:
        raise PackageNotFoundError(
            "The requested package could not be found.",
        )

    # Always acquire the lesson type lock first.
    _lock_lesson_type(
        lesson_type_id,
    )

    # Acquire the package lock second.
    package = _get_package(
        package_id,
        lock=True,
    )

    # Another transaction might have changed the package's lesson type after our
    # preliminary lookup.
    if package.lesson_type_id != lesson_type_id:
        raise PackageConcurrentUpdateError(
            "The package's lesson type changed during this operation. Please try "
            "again.",
        )

    # Deletion requires an inactive package.
    if package.is_active:
        raise PackageActiveError(
            "An active package cannot be deleted.",
        )

    has_relationships = (
        db.session.scalar(
            select(Package.id).where(
                Package.id == package.id,
                Package.student_packages.any(),
            ),
        ) is not None
    )

    if has_relationships:
        raise PackageRelationshipError(
            "A package with existing student packages cannot be deleted.",
        )

    old_values = {
        "lesson_type_id": package.lesson_type_id,
        "name": package.name,
        "description": package.description,
        "display_label": package.display_label,
        "ideal_for": package.ideal_for,
        "recommended_pace": package.recommended_pace,
        "lesson_count": package.lesson_count,
        "currency": package.currency,
        "price": str(package.price),
        "is_one_time": package.is_one_time,
        "is_active": package.is_active,
    }

    record_user_audit_event(
        actor=actor,
        action="package.deleted",
        entity_type="package",
        entity_id=package.id,
        old_values=old_values,
    )

    db.session.delete(package)
    db.session.flush()

    return package_id
