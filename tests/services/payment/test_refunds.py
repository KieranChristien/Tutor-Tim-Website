from decimal import Decimal

import pytest
from sqlalchemy import func, select

from web import db
from web.models.outbox import OutboxEvent
from web.models.lesson import LessonType
from web.models.package import (
    CreditTransaction,
    CreditTransactionSource,
    CreditTransactionType,
    StudentPackageStatus,
)
from web.models.payment import PaymentRefund, PaymentStatus
from web.services.credit import apply_credit_change
from web.services.payment.refunds import (
    PaymentRefundConflictError,
    PaymentRefundError,
    finalize_package_refund,
    list_refund_pending_package_ids,
    record_successful_payment_refund,
)


def test_partial_refund_updates_payment_without_freezing_package(paid_purchase_factory):
    _, _, student_package, payment = paid_purchase_factory()
    refund = record_successful_payment_refund(
        payment_id=payment.id,
        amount=Decimal("100.00"),
        idempotency_key="refund-partial-1",
        provider_refund_reference="provider-refund-1",
        reason="Partial goodwill refund",
    )
    assert refund.amount == Decimal("100.00")
    assert refund.reason == "Partial goodwill refund"
    assert payment.refunded_amount == Decimal("100.00")
    assert payment.status == PaymentStatus.PARTIALLY_REFUNDED
    assert student_package.status == StudentPackageStatus.ACTIVE
    assert student_package.credits_remaining == student_package.credits_granted


def test_full_refund_freezes_then_finalizes_package(paid_purchase_factory):
    _, _, student_package, payment = paid_purchase_factory()
    record_successful_payment_refund(
        payment_id=payment.id,
        amount=payment.amount,
        idempotency_key="refund-full-1",
        provider_refund_reference="provider-refund-full",
    )
    assert payment.status == PaymentStatus.REFUNDED
    assert student_package.status == StudentPackageStatus.PENDING_REFUND

    finalized = finalize_package_refund(
        student_package_id=student_package.id,
        payment_id=payment.id,
        idempotency_key="remove-unused-credit-1",
    )
    assert finalized.status == StudentPackageStatus.REFUNDED
    assert finalized.credits_remaining == 0
    refund_transaction = db.session.scalar(
        select(CreditTransaction).where(
            CreditTransaction.student_package_id == student_package.id,
            CreditTransaction.transaction_type == "refund_package",
        ),
    )
    assert refund_transaction.amount == -student_package.credits_granted


def test_duplicate_refund_returns_existing_record(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    first = record_successful_payment_refund(
        payment_id=payment.id, amount=Decimal("50.00"),
        idempotency_key="same-refund", provider_refund_reference="refund-ref-1",
    )
    second = record_successful_payment_refund(
        payment_id=payment.id, amount=Decimal("50.00"),
        idempotency_key="same-refund", provider_refund_reference="refund-ref-1",
    )
    assert first.id == second.id
    assert payment.refunded_amount == Decimal("50.00")
    assert db.session.scalar(select(func.count()).select_from(PaymentRefund)) == 1


def test_same_refund_key_with_different_amount_conflicts(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    record_successful_payment_refund(
        payment_id=payment.id, amount=Decimal("50.00"),
        idempotency_key="refund-key", provider_refund_reference="refund-ref-2",
    )
    with pytest.raises(PaymentRefundConflictError):
        record_successful_payment_refund(
            payment_id=payment.id, amount=Decimal("75.00"),
            idempotency_key="refund-key", provider_refund_reference="refund-ref-2",
        )


def test_refund_cannot_exceed_payment_amount(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    with pytest.raises(PaymentRefundError, match="exceed"):
        record_successful_payment_refund(
            payment_id=payment.id, amount=payment.amount + Decimal("0.01"),
            idempotency_key="too-much",
        )


@pytest.mark.parametrize(
    "amount",
    [Decimal("0.00"), Decimal("-1.00"), Decimal("10.001")],
)
def test_refund_rejects_invalid_amount(paid_purchase_factory, amount):
    _, _, _, payment = paid_purchase_factory()
    with pytest.raises(ValueError):
        record_successful_payment_refund(
            payment_id=payment.id, amount=amount, idempotency_key="invalid-amount",
        )


def test_partial_refund_cannot_be_finalized(paid_purchase_factory):
    _, _, student_package, payment = paid_purchase_factory()
    record_successful_payment_refund(
        payment_id=payment.id, amount=Decimal("10.00"), idempotency_key="partial-only",
    )
    with pytest.raises(PaymentRefundError, match="fully refunded"):
        finalize_package_refund(
            student_package_id=student_package.id,
            payment_id=payment.id,
            idempotency_key="premature-finalize",
        )


def test_full_refund_creates_outbox_events(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    before = db.session.scalar(select(func.count()).select_from(OutboxEvent))
    record_successful_payment_refund(
        payment_id=payment.id, amount=payment.amount, idempotency_key="event-refund",
    )
    after = db.session.scalar(select(func.count()).select_from(OutboxEvent))
    assert after == before + 2


def test_list_refund_pending_ids_and_limit_validation(paid_purchase_factory):
    _, _, student_package, payment = paid_purchase_factory()
    record_successful_payment_refund(
        payment_id=payment.id, amount=payment.amount, idempotency_key="pending-list",
    )
    assert list_refund_pending_package_ids() == [student_package.id]
    with pytest.raises(ValueError):
        list_refund_pending_package_ids(limit=0)


def test_finalized_refund_is_idempotent(paid_purchase_factory):
    _, _, student_package, payment = paid_purchase_factory()
    record_successful_payment_refund(
        payment_id=payment.id,
        amount=payment.amount,
        idempotency_key="refund-final-idem",
    )
    first = finalize_package_refund(
        student_package_id=student_package.id, payment_id=payment.id,
        idempotency_key="refund-finalize-idem",
    )
    second = finalize_package_refund(
        student_package_id=student_package.id, payment_id=payment.id,
        idempotency_key="another-finalize-key",
    )
    assert first.id == second.id
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 2


def test_full_refund_cannot_finalize_while_a_booked_lesson_is_unresolved(
    paid_purchase_factory, lesson_factory,
):
    student, _, student_package, payment = paid_purchase_factory()
    lesson_type = db.session.get(LessonType, student_package.lesson_type_id)
    lesson = lesson_factory(student=student, lesson_type=lesson_type)

    apply_credit_change(
        student_package.id,
        amount=-1,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        idempotency_key="book-before-full-refund",
        description="Book lesson before refund",
        source=CreditTransactionSource.STUDENT,
        created_by_id=student.id,
        lesson_id=lesson.id,
    )

    record_successful_payment_refund(
        payment_id=payment.id,
        amount=payment.amount,
        idempotency_key="full-refund-with-open-lesson",
    )

    with pytest.raises(PaymentRefundError, match="unresolved lessons"):
        finalize_package_refund(
            student_package_id=student_package.id,
            payment_id=payment.id,
            idempotency_key="must-wait-for-lesson",
        )

    assert student_package.status == StudentPackageStatus.PENDING_REFUND
    assert student_package.credits_remaining == student_package.credits_granted - 1


def test_refund_outbox_event_contains_persisted_refund_id(
    paid_purchase_factory,
):
    _, _, _, payment = paid_purchase_factory()

    refund = record_successful_payment_refund(
        payment_id=payment.id,
        amount=Decimal("50.00"),
        idempotency_key="refund-payload-test",
        provider_refund_reference="provider-refund-payload-test",
    )

    events = db.session.scalars(
        select(OutboxEvent).where(
            OutboxEvent.event_type == "payment.refund_succeeded",
        ),
    ).all()

    refund_event = next(
        (
            event
            for event in events
            if event.payload.get("refund_id") == refund.id
        ),
        None,
    )

    assert refund.id is not None
    assert refund_event is not None
    assert refund_event.payload["payment_id"] == payment.id
