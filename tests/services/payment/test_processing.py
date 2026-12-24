import pytest
from sqlalchemy import func, select

from web import db
from web.models.outbox import OutboxEvent
from web.models.package import CreditTransaction, StudentPackageStatus
from web.models.payment import PaymentStatus
from web.services.payment.processing import (
    PaymentProcessingError,
    confirm_payment_success,
    record_payment_cancellation,
    record_payment_failure,
)


def test_confirm_success_grants_credits_and_activates_package(
    student_package_factory, payment_factory, user_factory, package_factory,
):
    student = user_factory()
    catalog_package = package_factory()
    student_package = student_package_factory(
        student=student, package=catalog_package,
        credits_granted=catalog_package.lesson_count, credits_remaining=0,
        price_paid=catalog_package.price,
        status=StudentPackageStatus.PENDING_PAYMENT,
    )
    payment = payment_factory(student_package=student_package, created_by=student)

    result = confirm_payment_success(
        payment_id=payment.id,
        provider_reference="provider-abc-123",
        idempotency_key="purchase-credit-grant-1",
    )

    assert result.status == PaymentStatus.SUCCEEDED
    assert result.provider_reference == "provider-abc-123"
    assert result.paid_at is not None
    assert student_package.status == StudentPackageStatus.ACTIVE
    assert student_package.credits_remaining == catalog_package.lesson_count
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 1
    assert db.session.scalar(select(func.count()).select_from(OutboxEvent)) == 2


def test_duplicate_success_is_idempotent(paid_purchase_factory):
    _, _, student_package, payment = paid_purchase_factory()
    original_paid_at = payment.paid_at
    again = confirm_payment_success(
        payment_id=payment.id,
        provider_reference=payment.provider_reference,
        idempotency_key="credit-grant-different-retry-key",
    )
    assert again.id == payment.id
    assert again.paid_at == original_paid_at
    assert student_package.credits_remaining == student_package.credits_granted
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 1
    assert db.session.scalar(select(func.count()).select_from(OutboxEvent)) == 2


def test_confirm_payment_rejects_conflicting_provider_reference(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    with pytest.raises(PaymentProcessingError, match="different provider reference"):
        confirm_payment_success(
            payment_id=payment.id,
            provider_reference="some-other-reference",
            idempotency_key="not-the-same-payment",
        )


def test_confirm_payment_rejects_missing_payment():
    with pytest.raises(PaymentProcessingError, match="could not be found"):
        confirm_payment_success(
            payment_id=999999, provider_reference="provider-1", idempotency_key="key",
        )


def test_confirm_payment_rejects_blank_provider_reference(
    payment_factory,
    student_package_factory,
):
    student_package = student_package_factory()
    payment = payment_factory(student_package=student_package)
    with pytest.raises(ValueError, match="A valid provider reference is required."):
        confirm_payment_success(
            payment_id=payment.id, provider_reference="   ", idempotency_key="key",
        )


def test_failure_records_reason_without_granting_credits(
    student_package_factory, payment_factory,
):
    student_package = student_package_factory(
        status=StudentPackageStatus.PENDING_PAYMENT,
    )
    payment = payment_factory(student_package=student_package)
    result = record_payment_failure(
        payment_id=payment.id,
        failure_reason="Card declined",
        provider_reference="provider-fail-1",
    )
    assert result.status == PaymentStatus.FAILED
    assert result.failure_reason == "Card declined"
    assert result.provider_reference == "provider-fail-1"
    assert result.paid_at is None
    assert student_package.credits_remaining == 0
    assert student_package.status == StudentPackageStatus.UNSUCCESSFUL_PAYMENT
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 0


def test_delayed_failure_does_not_downgrade_success(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    result = record_payment_failure(
        payment_id=payment.id, failure_reason="Delayed failure notification",
    )
    assert result.status == PaymentStatus.SUCCEEDED
    assert result.paid_at is not None


def test_failure_rejects_blank_reason(payment_factory, student_package_factory):
    payment = payment_factory(student_package=student_package_factory())
    with pytest.raises(ValueError, match="failure reason"):
        record_payment_failure(payment_id=payment.id, failure_reason="  ")


def test_cancel_pending_payment_records_cancellation(
    payment_factory,
    student_package_factory,
):
    student_package = student_package_factory(
        status=StudentPackageStatus.PENDING_PAYMENT,
    )
    payment = payment_factory(
        student_package=student_package
    )

    result = record_payment_cancellation(
        payment_id=payment.id,
        reason="Customer changed mind",
    )

    assert result.status == PaymentStatus.CANCELLED
    assert result.failure_reason == "Customer changed mind"
    assert result.paid_at is None

    assert student_package.status == StudentPackageStatus.UNSUCCESSFUL_PAYMENT
    assert student_package.credits_remaining == 0


def test_cancelled_payment_cannot_be_marked_successful(
    payment_factory,
    student_package_factory,
):
    payment = payment_factory(student_package=student_package_factory())
    record_payment_cancellation(payment_id=payment.id)
    with pytest.raises(PaymentProcessingError, match="not in a state"):
        confirm_payment_success(
            payment_id=payment.id,
            provider_reference="late-success",
            idempotency_key="late-key",
        )


def test_successful_payment_cannot_be_cancelled(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    with pytest.raises(PaymentProcessingError, match="must be refunded"):
        record_payment_cancellation(payment_id=payment.id)


def test_payment_failure_does_not_change_status_after_cancellation(
    payment_factory, student_package_factory,
):
    payment = payment_factory(student_package=student_package_factory())
    record_payment_cancellation(payment_id=payment.id)
    result = record_payment_failure(
        payment_id=payment.id,
        failure_reason="Late failure",
    )
    assert result.status == PaymentStatus.CANCELLED


def test_success_rejects_payment_amount_different_from_package(
    student_package_factory, payment_factory,
):
    student_package = student_package_factory()
    payment = payment_factory(student_package=student_package)
    payment.amount = payment.amount + 1
    with pytest.raises(PaymentProcessingError, match="amount does not match"):
        confirm_payment_success(
            payment_id=payment.id,
            provider_reference="amount-mismatch-reference",
            idempotency_key="amount-mismatch-credit-key",
        )
    assert payment.status == PaymentStatus.PENDING
    assert student_package.credits_remaining == 0


def test_success_rejects_payment_currency_different_from_package(
    student_package_factory, payment_factory,
):
    student_package = student_package_factory()
    payment = payment_factory(student_package=student_package)
    payment.currency = "EUR"
    with pytest.raises(PaymentProcessingError, match="currency does not match"):
        confirm_payment_success(
            payment_id=payment.id,
            provider_reference="currency-mismatch-reference",
            idempotency_key="currency-mismatch-credit-key",
        )
    assert payment.status == PaymentStatus.PENDING
    assert student_package.credits_remaining == 0
