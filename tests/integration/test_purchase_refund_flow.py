from decimal import Decimal

import pytest
from sqlalchemy import func, select

from web import db
from web.models.outbox import OutboxEvent
from web.models.package import CreditTransaction, StudentPackageStatus
from web.models.payment import PaymentStatus
from web.services.package.free import claim_free_package
from web.services.package.purchase import create_package_purchase
from web.services.payment.processing import confirm_payment_success
from web.services.payment.refunds import (
    finalize_package_refund,
    record_successful_payment_refund,
)


@pytest.mark.integration
def test_free_package_claim_is_atomic_and_idempotent(user_factory, package_factory):
    student = user_factory()
    catalog_package = package_factory(price=Decimal("0.00"), lesson_count=4)
    first = claim_free_package(
        student_id=student.id, package_id=catalog_package.id,
        idempotency_key="integration-free-claim",
    )
    second = claim_free_package(
        student_id=student.id, package_id=catalog_package.id,
        idempotency_key="integration-free-claim",
    )
    assert first.id == second.id
    assert first.status == StudentPackageStatus.ACTIVE
    assert first.credits_remaining == 4
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 1
    assert db.session.scalar(select(func.count()).select_from(OutboxEvent)) == 1


@pytest.mark.integration
def test_paid_package_purchase_then_confirm_grants_credits(
    user_factory,
    package_factory,
):
    student = user_factory()
    catalog_package = package_factory(price=Decimal("250.00"), lesson_count=5)
    student_package, payment = create_package_purchase(
        student_id=student.id,
        package_id=catalog_package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="integration-paid-purchase",
    )
    assert student_package.status == StudentPackageStatus.PENDING_PAYMENT
    assert student_package.credits_remaining == 0

    confirm_payment_success(
        payment_id=payment.id,
        provider_reference="integration-provider-ref",
        idempotency_key="integration-credit-grant",
    )
    assert payment.status == PaymentStatus.SUCCEEDED
    assert student_package.status == StudentPackageStatus.ACTIVE
    assert student_package.credits_remaining == 5
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 1
    assert db.session.scalar(select(func.count()).select_from(OutboxEvent)) == 3


@pytest.mark.integration
def test_full_refund_removes_unused_credits_after_payment_refund(paid_purchase_factory):
    _, catalog_package, student_package, payment = paid_purchase_factory(
        is_one_time=True,
    )
    record_successful_payment_refund(
        payment_id=payment.id,
        amount=payment.amount,
        idempotency_key="integration-full-refund",
        provider_refund_reference="integration-refund-ref",
    )
    assert student_package.status == StudentPackageStatus.PENDING_REFUND
    assert student_package.credits_remaining == student_package.credits_granted

    finalize_package_refund(
        student_package_id=student_package.id,
        payment_id=payment.id,
        idempotency_key="integration-remove-credits",
    )

    assert student_package.status == StudentPackageStatus.REFUNDED
    assert student_package.credits_remaining == 0

    amounts = db.session.scalars(
        select(CreditTransaction.amount).where(
            CreditTransaction.student_package_id == student_package.id,
        ).order_by(CreditTransaction.id),
    ).all()

    assert amounts == [
        student_package.credits_granted,
        -student_package.credits_granted,
    ]

    new_acquisition, new_payment = create_package_purchase(
        student_id=student_package.student_id,
        package_id=catalog_package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="integration-purchase-after-refund",
    )

    assert new_acquisition.id != student_package.id
    assert new_acquisition.status == StudentPackageStatus.PENDING_PAYMENT
    assert new_acquisition.is_one_time is True

    assert new_payment.id is not None
    assert new_payment.status == PaymentStatus.PENDING
