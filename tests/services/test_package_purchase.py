from decimal import Decimal

import pytest
from sqlalchemy import func, select

from web import db
from web.models.outbox import OutboxEvent
from web.models.package import StudentPackage, StudentPackageStatus
from web.models.payment import Payment, PaymentProvider, PaymentMethod, PaymentStatus
from web.models.user import UserRole
from web.services.package_purchase import (
    PackagePurchaseConflictError,
    PackagePurchaseError,
    PackageUnavailableError,
    create_package_purchase,
)


def test_create_purchase_creates_pending_package_payment_and_event(
    user_factory,
    package_factory,
):
    student = user_factory()
    package = package_factory(price=Decimal("350.00"), lesson_count=6)
    student_package, payment = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider=PaymentProvider.PAYFAST,
        method=PaymentMethod.HOSTED_CHECKOUT,
        idempotency_key="purchase-1",
    )
    assert student_package.status == StudentPackageStatus.PENDING_PAYMENT
    assert student_package.credits_granted == 6
    assert student_package.credits_remaining == 0
    assert payment.status == PaymentStatus.PENDING
    assert payment.amount == Decimal("350.00")
    assert db.session.scalar(select(func.count()).select_from(OutboxEvent)) == 1
    assert db.session.scalar(select(func.count()).select_from(Payment)) == 1


def test_purchase_does_not_grant_credits_before_payment(user_factory, package_factory):
    student = user_factory()
    package = package_factory()
    student_package, _ = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="pending-purchase",
    )
    assert student_package.credits_remaining == 0
    from web.models.package import CreditTransaction
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 0


def test_identical_purchase_request_returns_existing_records(
    user_factory,
    package_factory,
):
    student = user_factory()
    package = package_factory()
    first = create_package_purchase(
        student_id=student.id, package_id=package.id,
        provider="payfast", method="hosted_checkout", idempotency_key="same-purchase",
    )
    second = create_package_purchase(
        student_id=student.id, package_id=package.id,
        provider="payfast", method="hosted_checkout", idempotency_key="same-purchase",
    )
    assert first[0].id == second[0].id
    assert first[1].id == second[1].id
    assert db.session.scalar(select(func.count()).select_from(StudentPackage)) == 1
    assert db.session.scalar(select(func.count()).select_from(Payment)) == 1


def test_reusing_purchase_key_for_another_package_conflicts(
    user_factory,
    package_factory,
):
    student = user_factory()
    first_package = package_factory()
    second_package = package_factory()
    create_package_purchase(
        student_id=student.id, package_id=first_package.id,
        provider="payfast", method="hosted_checkout", idempotency_key="same-key",
    )
    with pytest.raises(PackagePurchaseConflictError):
        create_package_purchase(
            student_id=student.id, package_id=second_package.id,
            provider="payfast", method="hosted_checkout", idempotency_key="same-key",
        )


def test_reusing_purchase_key_for_another_student_conflicts(
    user_factory,
    package_factory,
):
    student_one = user_factory()
    student_two = user_factory()
    package = package_factory()
    create_package_purchase(
        student_id=student_one.id, package_id=package.id,
        provider="payfast", method="hosted_checkout", idempotency_key="same-key",
    )
    with pytest.raises(PackagePurchaseConflictError):
        create_package_purchase(
            student_id=student_two.id, package_id=package.id,
            provider="payfast", method="hosted_checkout", idempotency_key="same-key",
        )


def test_reusing_key_with_different_provider_or_method_conflicts(
    user_factory,
    package_factory,
):
    student = user_factory()
    package = package_factory()
    create_package_purchase(
        student_id=student.id, package_id=package.id,
        provider="payfast", method="hosted_checkout", idempotency_key="provider-key",
    )
    with pytest.raises(PackagePurchaseConflictError):
        create_package_purchase(
            student_id=student.id, package_id=package.id,
            provider="paypal", method="hosted_checkout", idempotency_key="provider-key",
        )


def test_purchase_rejects_zero_price_package(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=Decimal("0.00"))
    with pytest.raises(PackageUnavailableError, match="zero-priced"):
        create_package_purchase(
            student_id=student.id, package_id=package.id,
            provider="payfast", method="hosted_checkout", idempotency_key="zero-price",
        )


def test_purchase_rejects_admin_account(user_factory, package_factory):
    admin = user_factory(role=UserRole.ADMIN)
    package = package_factory()
    with pytest.raises(PackagePurchaseError, match="Only a student"):
        create_package_purchase(
            student_id=admin.id,
            package_id=package.id,
            provider="payfast",
            method="hosted_checkout",
            idempotency_key="admin-purchase",
        )


@pytest.mark.parametrize("key", ["", "   ", "x" * 121, None])
def test_purchase_rejects_invalid_idempotency_key(user_factory, package_factory, key):
    student = user_factory()
    package = package_factory()
    with pytest.raises(ValueError):
        create_package_purchase(
            student_id=student.id, package_id=package.id,
            provider="payfast", method="hosted_checkout", idempotency_key=key,
        )


def test_purchase_rejects_invalid_provider_and_method(user_factory, package_factory):
    student = user_factory()
    package = package_factory()
    with pytest.raises(ValueError, match="Invalid payment provider"):
        create_package_purchase(
            student_id=student.id,
            package_id=package.id,
            provider="not-a-provider",
            method="hosted_checkout",
            idempotency_key="bad-provider",
        )
