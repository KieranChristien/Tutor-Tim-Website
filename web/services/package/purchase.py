from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from web import db
from web.models import LessonType
from web.models.package import (
    Package,
    StudentPackage,
    StudentPackageStatus,
)
from web.models.payment import (
    Payment,
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
)
from web.models.user import User, UserRole
from web.services.database import flush_session
from web.services.outbox import enqueue_outbox_event


class PackagePurchaseError(Exception):
    """Base exception for package purchase operations."""


class PackageUnavailableError(PackagePurchaseError):
    """Raised when the selected package cannot be purchased."""


class PackagePurchaseConflictError(PackagePurchaseError):
    """Raised when an idempotency key conflicts with an existing purchase."""


class PackageConcurrencyError(PackagePurchaseError):
    """Raised when the package changed while a purchase operation was running."""


class OneTimePackageAlreadyPurchasedError(PackagePurchaseError):
    """Raised when a student already owns a non-refunded one-time package."""


def create_package_purchase(
    *,
    student_id: int,
    package_id: int,
    provider: PaymentProvider | str,
    method: PaymentMethod | str,
    idempotency_key: str,
) -> tuple[StudentPackage, Payment]:
    """
    Create a pending student-package purchase and its payment record.

    This function does not call a payment provider and does not mark the
    payment as successful.

    The caller owns the transaction. This function flushes but never commits.

    The payment provider integration should subsequently:
      1. Create a checkout/payment session with the provider.
      2. Store the provider's stable payment reference on Payment.
      3. Store the checkout URL, if one is returned.
      4. Return the checkout URL to the application.

    The webhook flow is responsible for confirming payment and granting
    credits. Do not grant credits from the checkout redirect.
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
            "A non-empty idempotency key of at most 120 characters is required.",
        )

    try:
        provider = PaymentProvider(provider)
        method = PaymentMethod(method)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid payment provider or method.") from exc

    # Lock the student first. This prevents concurrent purchase requests
    # from bypassing student validation.
    student = db.session.scalar(
        select(User)
        .where(User.id == student_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if student is None or not student.is_active:
        raise PackagePurchaseError("The student does not exist or is inactive.")

    if student.role != UserRole.STUDENT:
        raise PackagePurchaseError("Only a student can purchase a package.")

    # Check the idempotency key before creating another StudentPackage.
    existing_payment = db.session.scalar(
        select(Payment).where(
            Payment.idempotency_key == idempotency_key,
        ),
    )

    if existing_payment is not None:
        existing_package = db.session.scalar(
            select(StudentPackage).where(
                StudentPackage.id == existing_payment.student_package_id,
            ),
        )

        if existing_package is None:
            raise PackagePurchaseConflictError(
                "The existing payment has no associated student package.",
            )

        if existing_package.student_id != student_id:
            raise PackagePurchaseConflictError(
                "This idempotency key belongs to another student.",
            )

        if existing_package.package_id != package_id:
            raise PackagePurchaseConflictError(
                "This idempotency key belongs to another package.",
            )

        if (
                existing_payment.provider != provider
                or existing_payment.method != method
        ):
            raise PackagePurchaseConflictError(
                "This idempotency key belongs to a different payment method.",
            )

        return existing_package, existing_payment

    # Get lesson type id without locking package
    lesson_type_id = db.session.scalar(
        select(Package.lesson_type_id).where(
            Package.id == package_id,
        ),
    )

    if lesson_type_id is None:
        raise PackageUnavailableError(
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

    # Lock the package so that a package being deactivated cannot be purchased
    # concurrently with this operation.
    package = db.session.scalar(
        select(Package)
        .where(Package.id == package_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if package is None:
        raise PackageUnavailableError(
            "The selected package does not exist.",
        )

    # Another transaction might have changed the package's lesson type after our
    # preliminary lookup.
    if package.lesson_type_id != lesson_type_id:
        raise PackageConcurrencyError(
            "The package's lesson type changed during this operation. Please try "
            "again.",
        )

    if not package.is_active:
        raise PackageUnavailableError(
            "The selected package is not available.",
        )

    if lesson_type is None or not lesson_type.is_active:
        raise PackageUnavailableError(
            "The selected package's lesson type is not available.",
        )

    if package.lesson_count <= 0:
        raise PackageUnavailableError(
            "The selected package does not grant any lessons.",
        )

    if package.price <= Decimal("0.00"):
        raise PackageUnavailableError(
            "A zero-priced package must use the free-package claim flow.",
        )

    if (
            not isinstance(package.currency, str)
            or len(package.currency) != 3
            or package.currency != package.currency.upper()
    ):
        raise PackageUnavailableError(
            "The package has an invalid currency configuration.",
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
            raise OneTimePackageAlreadyPurchasedError(
                "This one-time package has already been purchased.",
            )

    # Create the package acquisition in a pending state. Credits are not
    # granted until a verified successful payment is processed.
    student_package = StudentPackage(
        student_id=student.id,
        package_id=package.id,
        lesson_type_id=package.lesson_type_id,
        package_name=package.name,
        currency=package.currency,
        price_paid=package.price,
        credits_granted=package.lesson_count,
        credits_remaining=0,
        status=StudentPackageStatus.PENDING_PAYMENT,
        acquisition_idempotency_key=idempotency_key,
        is_one_time=package.is_one_time,
    )

    db.session.add(student_package)

    if not flush_session(
            error_message=None,
            debug_message="Failed to persist student package purchase.",
            rollback_on_error=False,
    ):
        raise PackagePurchaseError(
            "Unable to create the student package purchase.",
        )

    payment = Payment(
        student_package_id=student_package.id,
        created_by_id=student.id,
        provider=provider,
        method=method,
        status=PaymentStatus.PENDING,
        amount=package.price,
        refunded_amount=Decimal("0.00"),
        currency=package.currency,
        idempotency_key=idempotency_key,
    )

    db.session.add(payment)

    if not flush_session(
            error_message=None,
            debug_message="Failed to persist payment for package purchase.",
            rollback_on_error=False,
    ):
        raise PackagePurchaseError(
            "Unable to create the payment for this purchase.",
        )

    enqueue_outbox_event(
        "package.purchase_created",
        {
            "student_package_id": student_package.id,
            "payment_id": payment.id,
            "student_id": student.id,
            "package_id": package.id,
            "provider": provider.value,
            "amount": str(payment.amount),
            "currency": payment.currency,
        },
        event_key=f"payment:{payment.id}:created",
        aggregate_type="payment",
        aggregate_id=payment.id,
    )

    return student_package, payment
