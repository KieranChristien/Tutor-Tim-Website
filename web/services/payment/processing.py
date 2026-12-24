from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from web import db
from web.models.package import (
    CreditTransactionType,
    CreditTransactionSource,
    StudentPackage,
    StudentPackageStatus,
)
from web.models.payment import Payment, PaymentStatus
from web.services.credit import apply_credit_change
from web.services.outbox import enqueue_outbox_event


class PaymentProcessingError(Exception):
    """Base exception for payment processing."""


def _lock_payment_and_student_package(
    payment_id: int,
) -> tuple[Payment, StudentPackage]:
    """
    Load and lock a payment and its associated student package.

    Locks StudentPackage before Payment to maintain a consistent lock order
    across payment processing operations.
    """

    # Read the payment first to establish its associated student package ID.
    # This is a preliminary, non-locking lookup.
    payment_snapshot = db.session.get(Payment, payment_id)

    if payment_snapshot is None:
        raise PaymentProcessingError("The payment could not be found.")

    # Lock the student package first.
    package = db.session.scalar(
        select(StudentPackage)
        .where(
            StudentPackage.id == payment_snapshot.student_package_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if package is None:
        raise PaymentProcessingError("The student package could not be found.")

    # Lock and refresh the payment second.
    payment = db.session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if payment is None:
        raise PaymentProcessingError("The payment could not be found.")

    if payment.student_package_id != package.id:
        raise PaymentProcessingError(
            "The payment/package relationship is invalid.",
        )

    return payment, package


def _normalize_provider_reference(
    provider_reference: str,
):
    if not isinstance(provider_reference, str):
        raise ValueError("provider_reference must be a string.")

    provider_reference = provider_reference.strip()

    if (
            not provider_reference
            or len(provider_reference) > 255
    ):
        raise ValueError("A valid provider reference is required.")

    return provider_reference


def confirm_payment_success(
    *,
    payment_id: int,
    provider_reference: str,
    idempotency_key: str,
) -> Payment:
    """
    Confirm a successful payment and grant the package credits.

    Call only after the provider adapter has verified:
      - the webhook signature;
      - the provider event identity;
      - the merchant/account receiving the payment;
      - the provider payment reference;
      - the amount and currency;
      - the payment's association with this purchase.

    The caller owns the transaction. This function never commits.
    """

    provider_reference = _normalize_provider_reference(provider_reference)

    payment, package = _lock_payment_and_student_package(payment_id)

    if payment.provider_reference not in {None, provider_reference}:
        raise PaymentProcessingError(
            "The payment already has a different provider reference.",
        )

    if payment.status in {
        PaymentStatus.SUCCEEDED,
        PaymentStatus.PARTIALLY_REFUNDED,
        PaymentStatus.REFUNDED,
    }:
        # A duplicate success event must not grant credits again.
        if payment.provider_reference != provider_reference:
            raise PaymentProcessingError(
                "The successful payment has a different provider reference.",
            )

        return payment

    if payment.status not in {
        PaymentStatus.PENDING,
        PaymentStatus.PROCESSING,
    }:
        raise PaymentProcessingError(
            "The payment is not in a state that can succeed.",
        )

    if payment.refunded_amount != 0:
        raise PaymentProcessingError(
            "A payment with a refund cannot be confirmed as a new success.",
        )

    if package.status != StudentPackageStatus.PENDING_PAYMENT:
        raise PaymentProcessingError(
            "The student package is not awaiting payment.",
        )

    if payment.amount != package.price_paid:
        raise PaymentProcessingError(
            "The payment amount does not match the package purchase amount.",
        )

    if payment.currency != package.currency:
        raise PaymentProcessingError(
            "The payment currency does not match the package currency.",
        )

    payment.provider_reference = provider_reference
    payment.status = PaymentStatus.SUCCEEDED
    payment.paid_at = datetime.now(timezone.utc)
    payment.failure_reason = None

    # apply_credit_change validates the persisted payment state and grants
    # the package's initial credits through the immutable credit ledger.
    apply_credit_change(
        package.id,
        amount=package.credits_granted,
        transaction_type=CreditTransactionType.PURCHASE_PACKAGE,
        idempotency_key=idempotency_key,
        description="Package credits granted after confirmed payment.",
        source=CreditTransactionSource.PAYMENT_PROVIDER,
        payment_id=payment.id,
    )

    enqueue_outbox_event(
        "payment.succeeded",
        {
            "payment_id": payment.id,
            "student_package_id": package.id,
            "student_id": package.student_id,
            "provider": payment.provider.value,
            "provider_reference": payment.provider_reference,
            "amount": str(payment.amount),
            "currency": payment.currency,
        },
        event_key=f"payment:{payment.id}:succeeded",
        aggregate_type="payment",
        aggregate_id=payment.id,
    )

    enqueue_outbox_event(
        "student_package.activated",
        {
            "student_package_id": package.id,
            "student_id": package.student_id,
            "credits_granted": package.credits_granted,
        },
        event_key=f"student-package:{package.id}:activated",
        aggregate_type="student_package",
        aggregate_id=package.id,
    )

    return payment


def record_payment_failure(
    *,
    payment_id: int,
    failure_reason: str,
    provider_reference: str | None = None,
) -> Payment:
    """
    Record a provider-confirmed payment failure.

    This does not grant or remove credits. It must not overwrite a payment
    that has already succeeded or been refunded.
    """

    if (
            not isinstance(failure_reason, str)
            or not failure_reason.strip()
            or len(failure_reason) > 4000
    ):
        raise ValueError("A valid payment failure reason is required.")

    if provider_reference is not None:
        provider_reference = _normalize_provider_reference(provider_reference)

    payment, package = _lock_payment_and_student_package(payment_id)

    if payment.status in {
        PaymentStatus.SUCCEEDED,
        PaymentStatus.PARTIALLY_REFUNDED,
        PaymentStatus.REFUNDED,
    }:
        # A delayed failure event must not downgrade a successful payment.
        return payment

    if payment.status == PaymentStatus.CANCELLED:
        return payment

    if payment.status == PaymentStatus.FAILED:
        if package.status != StudentPackageStatus.UNSUCCESSFUL_PAYMENT:
            raise PaymentProcessingError(
                "The failed payment's student package has an invalid status.",
            )

        if (
                provider_reference is not None
                and payment.provider_reference not in {None, provider_reference}
        ):
            raise PaymentProcessingError(
                "The provider reference does not match this payment.",
            )

        return payment

    if payment.status not in {
        PaymentStatus.PENDING,
        PaymentStatus.PROCESSING,
    }:
        raise PaymentProcessingError(
            "The payment cannot be marked as failed from its current state.",
        )

    if (
            provider_reference is not None
            and payment.provider_reference not in {None, provider_reference}
    ):
        raise PaymentProcessingError(
            "The provider reference does not match this payment.",
        )

    if package.status != StudentPackageStatus.PENDING_PAYMENT:
        raise PaymentProcessingError(
            "The student package is not awaiting payment.",
        )

    if provider_reference is not None:
        payment.provider_reference = provider_reference

    payment.status = PaymentStatus.FAILED
    payment.failure_reason = failure_reason.strip()
    payment.paid_at = None

    # The acquisition is now terminal and no longer reserves a one-time package.
    package.status = StudentPackageStatus.UNSUCCESSFUL_PAYMENT

    enqueue_outbox_event(
        "payment.failed",
        {
            "payment_id": payment.id,
            "student_package_id": package.id,
            "failure_reason": payment.failure_reason,
        },
        event_key=f"payment:{payment.id}:failed",
        aggregate_type="payment",
        aggregate_id=payment.id,
    )

    return payment


def record_payment_cancellation(
    *,
    payment_id: int,
    reason: str | None = None,
) -> Payment:
    """Record a provider-confirmed cancellation of an unpaid payment."""

    payment, package = _lock_payment_and_student_package(payment_id)

    if payment.status in {
        PaymentStatus.SUCCEEDED,
        PaymentStatus.PARTIALLY_REFUNDED,
        PaymentStatus.REFUNDED,
    }:
        raise PaymentProcessingError(
            "A successful payment cannot be cancelled; it must be refunded.",
        )

    if payment.status == PaymentStatus.CANCELLED:
        if package.status != StudentPackageStatus.UNSUCCESSFUL_PAYMENT:
            raise PaymentProcessingError(
                "The cancelled payment's student package has an invalid status.",
            )

        return payment

    if payment.status not in {
        PaymentStatus.PENDING,
        PaymentStatus.PROCESSING,
    }:
        raise PaymentProcessingError(
            "The payment cannot be cancelled from its current state.",
        )

    if package.status != StudentPackageStatus.PENDING_PAYMENT:
        raise PaymentProcessingError(
            "The student package is not awaiting payment.",
        )

    payment.status = PaymentStatus.CANCELLED
    payment.failure_reason = (
        reason.strip()[:4000]
        if isinstance(reason, str) and reason.strip()
        else "Payment cancelled."
    )
    payment.paid_at = None

    # Release the one-time package acquisition.
    package.status = StudentPackageStatus.UNSUCCESSFUL_PAYMENT

    enqueue_outbox_event(
        "payment.cancelled",
        {
            "payment_id": payment.id,
            "student_package_id": package.id,
            "reason": payment.failure_reason,
        },
        event_key=f"payment:{payment.id}:cancelled",
        aggregate_type="payment",
        aggregate_id=payment.id,
    )

    return payment
