from decimal import Decimal

import pytest
from sqlalchemy import func, select

from web import db
from web.constants.currencies import BASE_CURRENCY
from web.models.outbox import OutboxEvent
from web.models.package import StudentPackage, StudentPackageStatus
from web.models.payment import Payment, PaymentProvider, PaymentMethod, PaymentStatus
from web.models.user import UserRole
from web.services.package.purchase import (
    PackagePurchaseConflictError,
    PackagePurchaseError,
    PackageUnavailableError,
    create_package_purchase, OneTimePackageAlreadyPurchasedError,
)
from web.services.payment.processing import (
    record_payment_cancellation,
    record_payment_failure,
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


def test_purchase_rejects_inactive_lesson_type(
    user_factory,
    lesson_type_factory,
    package_factory,
):
    student = user_factory()

    inactive_type = lesson_type_factory(
        is_active=False,
    )

    package = package_factory(
        lesson_type=inactive_type,
        is_active=True,
        price=Decimal("350.00"),
    )

    with pytest.raises(
            PackageUnavailableError,
            match="lesson type",
    ):
        create_package_purchase(
            student_id=student.id,
            package_id=package.id,
            provider="payfast",
            method="hosted_checkout",
            idempotency_key="inactive-lesson-type",
        )

    assert db.session.scalar(
        select(func.count()).select_from(StudentPackage),
    ) == 0

    assert db.session.scalar(
        select(func.count()).select_from(Payment),
    ) == 0


def test_purchase_rejects_missing_package(user_factory):
    student = user_factory()

    with pytest.raises(PackageUnavailableError, match="does not exist"):
        create_package_purchase(
            student_id=student.id,
            package_id=999999,
            provider="payfast",
            method="hosted_checkout",
            idempotency_key="missing-package",
        )


def test_purchase_normalises_idempotency_key(
    user_factory,
    package_factory,
):
    student = user_factory()
    package = package_factory()

    first = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="  normalised-purchase  ",
    )

    second = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="normalised-purchase",
    )

    assert first[0].id == second[0].id
    assert first[1].id == second[1].id
    assert first[1].idempotency_key == "normalised-purchase"


def test_purchase_preserves_existing_package_snapshot_after_catalogue_change(
    user_factory,
    package_factory,
    lesson_type_factory,
):
    first_student = user_factory()
    second_student = user_factory()

    original_type = lesson_type_factory(name="English")
    replacement_type = lesson_type_factory(name="Mathematics")

    package = package_factory(
        lesson_type=original_type,
        name="Original English Package",
        lesson_count=6,
        price=Decimal("350.00"),
        currency=BASE_CURRENCY,
        is_one_time=True,
    )

    original_student_package, original_payment = create_package_purchase(
        student_id=first_student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="original-paid-purchase",
    )

    # Simulate an administrator changing the catalogue package.
    package.name = "Updated Mathematics Package"
    package.lesson_type_id = replacement_type.id
    package.lesson_count = 10
    package.price = Decimal("700.00")
    package.currency = BASE_CURRENCY
    package.is_one_time = False

    db.session.flush()

    new_student_package, new_payment = create_package_purchase(
        student_id=second_student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="new-paid-purchase",
    )

    db.session.refresh(original_student_package)
    db.session.refresh(original_payment)

    # The original acquisition and payment remain unchanged.
    assert original_student_package.package_name == "Original English Package"
    assert original_student_package.is_one_time is True
    assert original_student_package.lesson_type_id == original_type.id
    assert original_student_package.credits_granted == 6
    assert original_student_package.price_paid == Decimal("350.00")
    assert original_student_package.currency == BASE_CURRENCY
    assert original_student_package.acquired_at is not None

    assert original_payment.amount == Decimal("350.00")
    assert original_payment.currency == BASE_CURRENCY

    # A subsequent purchase uses the current catalogue configuration.
    assert new_student_package.package_name == "Updated Mathematics Package"
    assert new_student_package.is_one_time is False
    assert new_student_package.lesson_type_id == replacement_type.id
    assert new_student_package.credits_granted == 10
    assert new_student_package.price_paid == Decimal("700.00")
    assert new_student_package.currency == BASE_CURRENCY
    assert new_student_package.acquired_at is not None

    assert new_payment.amount == Decimal("700.00")
    assert new_payment.currency == BASE_CURRENCY


def test_one_time_package_cannot_be_purchased_twice(
    user_factory,
    package_factory,
):
    student = user_factory()

    package = package_factory(
        is_one_time=True,
        price=Decimal("350.00"),
    )

    first, first_payment = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="one-time-purchase-1",
    )

    with pytest.raises(OneTimePackageAlreadyPurchasedError):
        create_package_purchase(
            student_id=student.id,
            package_id=package.id,
            provider="payfast",
            method="hosted_checkout",
            idempotency_key="one-time-purchase-2",
        )

    assert db.session.scalar(
        select(func.count()).select_from(StudentPackage),
    ) == 1

    assert db.session.scalar(
        select(func.count()).select_from(Payment),
    ) == 1

    assert first.status == StudentPackageStatus.PENDING_PAYMENT
    assert first_payment.status == PaymentStatus.PENDING


def test_refunded_one_time_package_can_be_purchased_again(
    user_factory,
    package_factory,
    student_package_factory,
):
    student = user_factory()

    package = package_factory(
        is_one_time=True,
        price=Decimal("350.00"),
    )

    previous_acquisition = student_package_factory(
        student=student,
        package=package,
        status=StudentPackageStatus.REFUNDED,
    )

    new_acquisition, payment = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="purchase-after-refund",
    )

    assert new_acquisition.id != previous_acquisition.id
    assert new_acquisition.status == StudentPackageStatus.PENDING_PAYMENT
    assert payment.status == PaymentStatus.PENDING


def test_recurring_package_can_be_purchased_multiple_times(
    user_factory,
    package_factory,
):
    student = user_factory()

    package = package_factory(
        is_one_time=False,
    )

    first, _ = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="recurring-purchase-1",
    )

    second, _ = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="recurring-purchase-2",
    )

    assert first.id != second.id


@pytest.mark.parametrize(
    "outcome",
    ["failure", "cancellation"],
)
def test_unsuccessful_one_time_purchase_can_be_retried(
    user_factory,
    package_factory,
    outcome,
):
    student = user_factory()

    package = package_factory(
        is_one_time=True,
        price=Decimal("350.00"),
    )

    # First purchase attempt.
    first_student_package, first_payment = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="one-time-first-attempt",
    )

    assert first_student_package.status == StudentPackageStatus.PENDING_PAYMENT

    # The provider confirms a terminal outcome.
    if outcome == "failure":
        record_payment_failure(
            payment_id=first_payment.id,
            failure_reason="Card declined",
            provider_reference="failed-reference",
        )
    else:
        record_payment_cancellation(
            payment_id=first_payment.id,
            reason="Customer cancelled checkout",
        )

    assert (
            first_student_package.status
            == StudentPackageStatus.UNSUCCESSFUL_PAYMENT
    )

    # The student can now create a new purchase attempt.
    second_student_package, second_payment = create_package_purchase(
        student_id=student.id,
        package_id=package.id,
        provider="payfast",
        method="hosted_checkout",
        idempotency_key="one-time-second-attempt",
    )

    assert second_student_package.id != first_student_package.id
    assert second_payment.id != first_payment.id

    assert second_student_package.status == StudentPackageStatus.PENDING_PAYMENT
    assert second_student_package.credits_remaining == 0
    assert second_payment.status == PaymentStatus.PENDING
