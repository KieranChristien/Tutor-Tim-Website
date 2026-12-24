from __future__ import annotations

import hashlib
from decimal import Decimal

from sqlalchemy import select

from web import db
from web.models import LessonType
from web.models.package import (
    CreditTransactionSource,
    CreditTransactionType,
    Package,
    StudentPackage,
    StudentPackageStatus,
)
from web.models.user import User, UserRole
from web.services.credit import apply_credit_change
from web.services.database import flush_session
from web.services.outbox import enqueue_outbox_event


class FreePackageError(Exception):
    """Base exception for free package claims."""


class FreePackageUnavailableError(FreePackageError):
    """Raised when the selected free package cannot be claimed."""


class FreePackageConflictError(FreePackageError):
    """Raised when an idempotency key conflicts with an earlier claim."""


class FreePackageConcurrencyError(FreePackageError):
    """Raised when the package changed while a claim operation was running."""


class OneTimeFreePackageAlreadyClaimedError(FreePackageError):
    """Raised when a student has already claimed a one-time free package."""


def _free_package_grant_idempotency_key(
    acquisition_idempotency_key: str,
) -> str:
    """
    Derive a stable, namespaced key for the credit-grant operation.

    The original acquisition key can be up to 120 characters.
    The derived key is always 83 characters.
    """

    digest = hashlib.sha256(
        acquisition_idempotency_key.encode("utf-8"),
    ).hexdigest()

    return f"free-package-grant:{digest}"


def claim_free_package(
    *,
    student_id: int,
    package_id: int,
    idempotency_key: str,
) -> StudentPackage:
    """
    Claim a free package and grant its credits through the credit ledger.

    Requirements:
      - the student must be active;
      - the package must be active;
      - the package price must be exactly zero;
      - the package must grant at least one credit;
      - the claim must have an idempotency key.

    This function does not create a Payment.

    The caller owns the transaction. This function flushes but never commits.
    """

    if (
            not isinstance(student_id, int)
            or isinstance(student_id, bool)
            or student_id <= 0
    ):
        raise ValueError("student_id must be a positive integer.")

    if (
            not isinstance(package_id, int)
            or isinstance(package_id, bool)
            or package_id <= 0
    ):
        raise ValueError("package_id must be a positive integer.")

    if not isinstance(idempotency_key, str):
        raise ValueError("A valid idempotency key is required.")

    idempotency_key = idempotency_key.strip()

    if not idempotency_key or len(idempotency_key) > 120:
        raise ValueError(
            "A valid idempotency key of at most 120 characters is required.",
        )

    credit_grant_idempotency_key = (
        _free_package_grant_idempotency_key(idempotency_key)
    )

    student = db.session.scalar(
        select(User)
        .where(User.id == student_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if student is None or not student.is_active:
        raise FreePackageError("The student does not exist or is inactive.")

    if student.role != UserRole.STUDENT:
        raise FreePackageError("Only a student can claim a free package.")

    # Return an identical previous claim. A key cannot be used to claim a
    # different package or to claim on behalf of a different student.
    existing = db.session.scalar(
        select(StudentPackage).where(
            StudentPackage.acquisition_idempotency_key == idempotency_key,
        ),
    )

    if existing is not None:
        if (
                existing.student_id != student_id
                or existing.package_id != package_id
        ):
            raise FreePackageConflictError(
                "This idempotency key belongs to a different package claim.",
            )

        return existing

    # Get lesson type id without locking package
    lesson_type_id = db.session.scalar(
        select(Package.lesson_type_id).where(
            Package.id == package_id,
        ),
    )

    if lesson_type_id is None:
        raise FreePackageUnavailableError(
            "The selected package does not exist.",
        )

    # Lock the associated lesson type while checking its availability.
    lesson_type = db.session.scalar(
        select(LessonType)
        .where(
            LessonType.id == lesson_type_id,
        )
        .with_for_update(read=True)
        .execution_options(
            populate_existing=True,
        ),
    )

    package = db.session.scalar(
        select(Package)
        .where(Package.id == package_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if package is None:
        raise FreePackageUnavailableError(
            "The selected package does not exist",
        )

    # Another transaction might have changed the package's lesson type after our
    # preliminary lookup.
    if package.lesson_type_id != lesson_type_id:
        raise FreePackageConcurrencyError(
            "The package's lesson type changed during this operation. Please try "
            "again.",
        )

    if not package.is_active:
        raise FreePackageUnavailableError(
            "The selected package is not available.",
        )

    if lesson_type is None or not lesson_type.is_active:
        raise FreePackageUnavailableError(
            "The selected package's lesson type is not available.",
        )

    if package.price != Decimal("0.00"):
        raise FreePackageUnavailableError(
            "Only a zero-priced package can be claimed as a free package.",
        )

    if package.lesson_count <= 0:
        raise FreePackageUnavailableError(
            "The free package must grant at least one credit.",
        )

    if package.is_one_time:
        existing_acquisition = db.session.scalar(
            select(StudentPackage.id).where(
                StudentPackage.student_id == student.id,
                StudentPackage.package_id == package.id,
                StudentPackage.is_one_time.is_(True),
                StudentPackage.status.not_in(
                    (
                        StudentPackageStatus.REFUNDED,
                        StudentPackageStatus.UNSUCCESSFUL_PAYMENT,
                    ),
                ),
            ).limit(1),
        )

        if existing_acquisition is not None:
            raise OneTimeFreePackageAlreadyClaimedError(
                "This one-time package has already been claimed.",
            )

    student_package = StudentPackage(
        student_id=student.id,
        package_id=package.id,
        lesson_type_id=package.lesson_type_id,
        package_name=package.name,
        currency=package.currency,
        price_paid=Decimal("0.00"),
        credits_granted=package.lesson_count,
        credits_remaining=0,
        status=StudentPackageStatus.PENDING_ACTIVATION,
        acquisition_idempotency_key=idempotency_key,
        is_one_time=package.is_one_time,
    )

    db.session.add(student_package)

    if not flush_session(
            error_message=None,
            debug_message="Failed to persist free student package.",
            rollback_on_error=False,
    ):
        raise FreePackageError(
            "Unable to create the free package claim.",
        )

    apply_credit_change(
        student_package.id,
        amount=student_package.credits_granted,
        transaction_type=CreditTransactionType.GRANT_FREE_PACKAGE,
        idempotency_key=credit_grant_idempotency_key,
        description="Free package credits granted.",
        source=CreditTransactionSource.STUDENT,
        created_by_id=student.id,
    )

    enqueue_outbox_event(
        "student_package.free_claimed",
        {
            "student_package_id": student_package.id,
            "student_id": student.id,
            "package_id": package.id,
            "credits_granted": student_package.credits_granted,
        },
        event_key=f"student-package:{student_package.id}:free-claimed",
        aggregate_type="student_package",
        aggregate_id=student_package.id,
    )

    return student_package
