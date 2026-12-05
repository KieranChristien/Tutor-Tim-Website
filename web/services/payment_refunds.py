from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select

from web import db
from web.models.package import (
    CreditTransaction,
    CreditTransactionType,
    CreditTransactionSource,
    StudentPackage,
    StudentPackageStatus,
)
from web.models.payment import (
    Payment,
    PaymentRefund,
    PaymentRefundStatus,
    PaymentStatus,
)
from web.services.credit import (
    has_unresolved_package_lessons,
    apply_credit_change,
)
from web.services.outbox import enqueue_outbox_event


class PaymentRefundError(Exception):
    """Base exception for payment refund operations."""


class PaymentRefundConflictError(PaymentRefundError):
    """Raised when a refund idempotency key conflicts with existing data."""


def record_successful_payment_refund(
        *,
        payment_id: int,
        amount: Decimal,
        idempotency_key: str,
        provider_reference: str | None = None,
        reason: str | None = None,
) -> PaymentRefund:
    """
    Record a refund that the payment provider has already confirmed.

    This function must only be called after the provider response or a
    verified provider webhook confirms that the refund succeeded.

    It does not make an HTTP request to the provider.

    The caller owns the transaction. This function never commits.
    """

    if not isinstance(amount, Decimal) or amount <= Decimal("0.00"):
        raise ValueError("Refund amount must be a positive Decimal.")

    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Refund amount must have at most two decimal places.")

    if (
            not isinstance(idempotency_key, str)
            or not idempotency_key.strip()
            or len(idempotency_key) > 120
    ):
        raise ValueError("A valid refund idempotency key is required.")

    if provider_reference is not None:
        if (
                not isinstance(provider_reference, str)
                or not provider_reference.strip()
                or len(provider_reference) > 255
        ):
            raise ValueError("Invalid provider refund reference.")

    if reason is not None and (
            not isinstance(reason, str) or len(reason) > 500
    ):
        raise ValueError("Refund reason must be at most 500 characters.")

    # Find the payment to establish its package ID, then lock in the
    # standard order: StudentPackage -> Payment.
    payment_snapshot = db.session.get(Payment, payment_id)

    if payment_snapshot is None:
        raise PaymentRefundError("The payment could not be found.")

    package = db.session.scalar(
        select(StudentPackage)
        .where(
            StudentPackage.id == payment_snapshot.student_package_id
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if package is None:
        raise PaymentRefundError("The student package could not be found.")

    payment = db.session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if payment is None:
        raise PaymentRefundError("The payment could not be found.")

    if payment.student_package_id != package.id:
        raise PaymentRefundError("The payment/package relationship is invalid.")

    if payment.status not in {
        PaymentStatus.SUCCEEDED,
        PaymentStatus.PARTIALLY_REFUNDED,
    }:
        raise PaymentRefundError(
            "Only a successful or partially refunded payment can be refunded."
        )

    if payment.paid_at is None:
        raise PaymentRefundError(
            "The payment has no successful payment timestamp."
        )

    existing = db.session.scalar(
        select(PaymentRefund).where(
            PaymentRefund.idempotency_key == idempotency_key
        )
    )

    if existing is not None:
        same_refund = (
                existing.payment_id == payment.id
                and existing.amount == amount
                and existing.currency == payment.currency
                and existing.provider_reference == provider_reference
        )

        if not same_refund:
            raise PaymentRefundConflictError(
                "This refund idempotency key belongs to another refund."
            )

        return existing

    new_total = payment.refunded_amount + amount

    if new_total > payment.amount:
        raise PaymentRefundError(
            "The refund would exceed the original payment amount."
        )

    refund = PaymentRefund(
        payment_id=payment.id,
        amount=amount,
        currency=payment.currency,
        status=PaymentRefundStatus.SUCCEEDED,
        idempotency_key=idempotency_key,
        provider_reference=provider_reference,
        reason=reason,
    )

    db.session.add(refund)

    payment.refunded_amount = new_total

    if new_total == payment.amount:
        payment.status = PaymentStatus.REFUNDED

        # Do not remove credits yet. Freeze the package against new
        # bookings while existing lesson obligations are resolved.
        package.status = StudentPackageStatus.PENDING_REFUND

    else:
        payment.status = PaymentStatus.PARTIALLY_REFUNDED

    enqueue_outbox_event(
        "payment.refund_succeeded",
        {
            "payment_id": payment.id,
            "student_package_id": package.id,
            "refund_amount": str(amount),
            "total_refunded": str(new_total),
            "payment_amount": str(payment.amount),
            "currency": payment.currency,
            "fully_refunded": new_total == payment.amount,
        },
        event_key=f"payment:{payment.id}:refund:{idempotency_key}",
        aggregate_type="payment",
        aggregate_id=payment.id,
    )

    if new_total == payment.amount:
        enqueue_outbox_event(
            "student_package.refund_pending",
            {
                "student_package_id": package.id,
                "payment_id": payment.id,
            },
            event_key=f"student-package:{package.id}:refund-pending",
            aggregate_type="student_package",
            aggregate_id=package.id,
        )

    db.session.flush()
    return refund


def finalize_package_refund(
        *,
        student_package_id: int,
        payment_id: int,
        idempotency_key: str,
) -> StudentPackage:
    """
    Remove the unused credits from a fully refunded package.

    This can only run after:
      - the payment has been fully refunded;
      - the package is in PENDING_REFUND;
      - all booked lessons have been resolved;
      - all cancellation refund decisions have been recorded;
      - every eligible lesson-credit refund has been applied.

    Credits already consumed by completed or ineligible lessons are not
    clawed back. This function removes only the remaining unused balance.

    The caller owns the transaction.
    """

    package = db.session.scalar(
        select(StudentPackage)
        .where(StudentPackage.id == student_package_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if package is None:
        raise PaymentRefundError("The student package could not be found.")

    payment = db.session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if payment is None:
        raise PaymentRefundError("The payment could not be found.")

    if payment.student_package_id != package.id:
        raise PaymentRefundError("The payment does not belong to this package.")

    if (
            payment.status != PaymentStatus.REFUNDED
            or payment.refunded_amount != payment.amount
    ):
        raise PaymentRefundError(
            "The associated payment has not been fully refunded."
        )

    if package.status == StudentPackageStatus.REFUNDED:
        return package

    if package.status != StudentPackageStatus.PENDING_REFUND:
        raise PaymentRefundError(
            "The package is not waiting for refund finalisation."
        )

    if has_unresolved_package_lessons(package.id):
        raise PaymentRefundError(
            "The package still has unresolved lessons or cancellation decisions."
        )

    ledger_balance = db.session.scalar(
        select(
            func.coalesce(func.sum(CreditTransaction.amount), 0)
        ).where(
            CreditTransaction.student_package_id == package.id
        )
    )
    ledger_balance = int(ledger_balance or 0)

    if ledger_balance < 0 or ledger_balance > package.credits_granted:
        raise PaymentRefundError(
            "The package credit ledger is inconsistent."
        )

    if ledger_balance != package.credits_remaining:
        raise PaymentRefundError(
            "The cached package balance does not match the credit ledger."
        )

    if ledger_balance > 0:
        apply_credit_change(
            package.id,
            amount=-ledger_balance,
            transaction_type=CreditTransactionType.REFUND_PACKAGE,
            idempotency_key=idempotency_key,
            description="Unused credits removed after full payment refund.",
            source=CreditTransactionSource.PAYMENT_PROVIDER,
            payment_id=payment.id,
        )
    else:
        # There are no unused credits to remove. Do not create a zero-value
        # ledger transaction; mark the package refunded directly.
        package.status = StudentPackageStatus.REFUNDED
        package.credits_remaining = 0
        db.session.flush()

    enqueue_outbox_event(
        "student_package.refund_finalized",
        {
            "student_package_id": package.id,
            "payment_id": payment.id,
            "credits_removed": ledger_balance,
        },
        event_key=f"student-package:{package.id}:refund-finalized",
        aggregate_type="student_package",
        aggregate_id=package.id,
    )

    db.session.flush()
    return package


def list_refund_pending_package_ids(*, limit: int = 100) -> list[int]:
    """Return packages eligible for a refund-finalisation check."""

    if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 1000
    ):
        raise ValueError("limit must be between 1 and 1000.")

    statement = (
        select(StudentPackage.id)
        .where(
            StudentPackage.status == StudentPackageStatus.PENDING_REFUND
        )
        .order_by(StudentPackage.id)
        .limit(limit)
    )

    return list(db.session.scalars(statement).all())
