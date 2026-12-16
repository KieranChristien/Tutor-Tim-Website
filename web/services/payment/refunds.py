from __future__ import annotations

from datetime import datetime, timezone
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
    apply_credit_change,
    has_unresolved_package_lessons,
)
from web.services.database import flush_session
from web.services.outbox import enqueue_outbox_event


class PaymentRefundError(Exception):
    """Base exception for payment refund operations."""


class PaymentRefundConflictError(PaymentRefundError):
    """Raised when an idempotency key conflicts with an existing refund."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def record_successful_payment_refund(
    *,
    payment_id: int,
    amount: Decimal,
    idempotency_key: str,
    provider_refund_reference: str | None = None,
    reason: str | None = None,
) -> PaymentRefund:
    """
    Record a refund already confirmed by the payment provider.

    This function does not contact the provider. The caller owns the
    transaction and must commit or roll it back.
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

    if provider_refund_reference is not None and (
            not provider_refund_reference.strip()
            or len(provider_refund_reference) > 255
    ):
        raise ValueError("Invalid provider refund reference.")

    if reason is not None and (
            not isinstance(reason, str)
            or len(reason) > 500
            or not reason.strip()
    ):
        raise ValueError("Refund reason must be non-empty and at most 500 characters.")

    # Establish the package, then lock StudentPackage before Payment.
    payment_snapshot = db.session.get(Payment, payment_id)

    if payment_snapshot is None:
        raise PaymentRefundError("The payment could not be found.")

    package = db.session.scalar(
        select(StudentPackage)
        .where(StudentPackage.id == payment_snapshot.student_package_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if package is None:
        raise PaymentRefundError("The student package could not be found.")

    payment = db.session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if payment is None or payment.student_package_id != package.id:
        raise PaymentRefundError("The payment/package relationship is invalid.")

    # Check idempotency before checking payment status. A retry of an
    # already successful full refund must return the existing refund.
    existing = db.session.scalar(
        select(PaymentRefund)
        .where(PaymentRefund.idempotency_key == idempotency_key)
        .with_for_update(),
    )

    if existing is not None:
        same_refund = (
            existing.payment_id == payment.id
            and existing.amount == amount
            and existing.currency == payment.currency
            and existing.provider == payment.provider
            and existing.provider_refund_reference == provider_refund_reference
        )

        if not same_refund:
            raise PaymentRefundConflictError(
                "This idempotency key belongs to a different refund.",
            )

        return existing

    if payment.status not in {
        PaymentStatus.SUCCEEDED,
        PaymentStatus.PARTIALLY_REFUNDED,
    }:
        raise PaymentRefundError(
            "Only a successful or partially refunded payment can be refunded.",
        )

    if payment.paid_at is None:
        raise PaymentRefundError("The payment has no successful payment timestamp.")

    new_total = payment.refunded_amount + amount

    if new_total > payment.amount:
        raise PaymentRefundError(
            "The refund would exceed the original payment amount.",
        )

    fully_refunded = new_total == payment.amount

    refund = PaymentRefund(
        payment_id=payment.id,
        provider=payment.provider,
        provider_refund_reference=provider_refund_reference,
        idempotency_key=idempotency_key,
        amount=amount,
        currency=payment.currency,
        status=PaymentRefundStatus.SUCCEEDED,
        reason=reason,
        succeeded_at=_now(),
    )

    db.session.add(refund)

    if not flush_session(
            error_message=None,
            debug_message="Failed to persist payment refund.",
            rollback_on_error=False,
    ):
        raise PaymentRefundError(
            "Unable to record the payment refund.",
        )

    payment.refunded_amount = new_total

    if fully_refunded:
        payment.status = PaymentStatus.REFUNDED
        package.status = StudentPackageStatus.PENDING_REFUND
    else:
        payment.status = PaymentStatus.PARTIALLY_REFUNDED

    enqueue_outbox_event(
        "payment.refund_succeeded",
        {
            "payment_id": payment.id,
            "refund_id": refund.id,
            "student_package_id": package.id,
            "refund_amount": str(amount),
            "total_refunded": str(new_total),
            "payment_amount": str(payment.amount),
            "currency": payment.currency,
            "fully_refunded": fully_refunded,
        },
        event_key=f"payment:{payment.id}:refund:{idempotency_key}",
        aggregate_type="payment",
        aggregate_id=payment.id,
    )

    if fully_refunded:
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

    return refund


def finalize_package_refund(
    *,
    student_package_id: int,
    payment_id: int,
    idempotency_key: str,
) -> StudentPackage:
    """
    Remove unused credits after a full monetary refund and after all
    lesson-related obligations have been resolved.
    """

    package = db.session.scalar(
        select(StudentPackage)
        .where(StudentPackage.id == student_package_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if package is None:
        raise PaymentRefundError("The student package could not be found.")

    payment = db.session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if payment is None or payment.student_package_id != package.id:
        raise PaymentRefundError("The payment does not belong to this package.")

    if (
            payment.status != PaymentStatus.REFUNDED
            or payment.refunded_amount != payment.amount
    ):
        raise PaymentRefundError("The payment has not been fully refunded.")

    if package.status == StudentPackageStatus.REFUNDED:
        return package

    if package.status != StudentPackageStatus.PENDING_REFUND:
        raise PaymentRefundError("The package is not pending refund finalisation.")

    if has_unresolved_package_lessons(package.id):
        raise PaymentRefundError(
            "The package still has unresolved lessons or cancellation decisions.",
        )

    ledger_balance = db.session.scalar(
        select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
            CreditTransaction.student_package_id == package.id,
        ),
    )
    ledger_balance = int(ledger_balance or 0)

    if not 0 <= ledger_balance <= package.credits_granted:
        raise PaymentRefundError("The package credit ledger is inconsistent.")

    if ledger_balance != package.credits_remaining:
        raise PaymentRefundError(
            "The cached package balance does not match the credit ledger.",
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
        package.status = StudentPackageStatus.REFUNDED
        package.credits_remaining = 0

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

    return package


def list_refund_pending_package_ids(*, limit: int = 100) -> list[int]:
    """Return package IDs awaiting refund finalisation."""

    if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 1000
    ):
        raise ValueError("limit must be between 1 and 1000.")

    statement = (
        select(StudentPackage.id)
        .where(StudentPackage.status == StudentPackageStatus.PENDING_REFUND)
        .order_by(StudentPackage.id)
        .limit(limit)
    )

    return list(db.session.scalars(statement).all())
