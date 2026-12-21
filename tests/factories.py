from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import count

import pytest

from web.constants.currencies import BASE_CURRENCY
from web.models.lesson import Lesson, LessonStatus, LessonType
from web.models.notification import Notification, NotificationChannel
from web.models.outbox import OutboxEvent
from web.models.package import Package, StudentPackage
from web.models.payment import (
    Payment,
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
)
from web.models.user import User, UserRole
from web.services.outbox import enqueue_outbox_event


# ==================================================
# USER FACTORY
# ==================================================

@pytest.fixture
def user_factory(db_session):
    sequence = count(1)

    def make_user(
        *,
        role: UserRole = UserRole.STUDENT,
        name: str | None = None,
        email: str | None = None,
        phone_number: str | None = None,
        is_active: bool = True,
        timezone_name: str = "Africa/Johannesburg",
    ) -> User:
        number = next(sequence)

        user = User(
            name=name or f"Test User {number}",
            email=(
                email
                if email is not None
                else f"user{number}@example.com"
            ),
            phone_number=phone_number,
            password_hash="test-password-hash",
            role=role,
            is_active=is_active,
            timezone=timezone_name,
        )

        db_session.add(user)
        db_session.flush()

        return user

    return make_user


# ==================================================
# LESSON TYPE FACTORY
# ==================================================

@pytest.fixture
def lesson_type_factory(db_session):
    sequence = count(1)

    def make_lesson_type(
        *,
        name: str | None = None,
        duration_minutes: int = 60,
        slot_interval_minutes: int = 60,
        is_active: bool = True,
    ) -> LessonType:
        number = next(sequence)

        item = LessonType(
            name=name or f"Lesson type {number}",
            duration_minutes=duration_minutes,
            slot_interval_minutes=slot_interval_minutes,
            is_active=is_active,
        )

        db_session.add(item)
        db_session.flush()

        return item

    return make_lesson_type


# ==================================================
# PACKAGE FACTORY
# ==================================================

@pytest.fixture
def package_factory(db_session, lesson_type_factory):
    sequence = count(1)

    def make_package(
        *,
        lesson_type: LessonType | None = None,
        name: str | None = None,
        display_label: str | None = None,
        ideal_for: str | None = None,
        recommended_pace: str | None = None,
        lesson_count: int = 5,
        currency: str = BASE_CURRENCY,
        price: Decimal = Decimal("500.00"),
        is_one_time: bool = False,
        is_active: bool = True,
    ) -> Package:
        number = next(sequence)

        lesson_type = lesson_type or lesson_type_factory()

        package = Package(
            lesson_type_id=lesson_type.id,
            name=name or f"Package {number}",
            display_label=display_label,
            ideal_for=ideal_for,
            recommended_pace=recommended_pace,
            lesson_count=lesson_count,
            currency=currency,
            price=price,
            is_one_time=is_one_time,
            is_active=is_active,
        )

        db_session.add(package)
        db_session.flush()

        return package

    return make_package


# ==================================================
# STUDENT PACKAGE FACTORY
# ==================================================

@pytest.fixture
def student_package_factory(db_session, user_factory, package_factory):
    def make_student_package(
        *,
        student: User | None = None,
        package: Package | None = None,
        package_name: str | None = None,
        credits_granted: int | None = None,
        credits_remaining: int | None = None,
        price_paid: Decimal | None = None,
        currency: str | None = None,
        status=None,
        acquisition_idempotency_key: str | None = None,
        is_one_time: bool | None = None,
    ) -> StudentPackage:
        from web.models.package import StudentPackageStatus

        student = student or user_factory()
        package = package or package_factory()

        granted = (
            credits_granted
            if credits_granted is not None
            else package.lesson_count
        )

        remaining = (
            credits_remaining
            if credits_remaining is not None
            else 0
        )

        item = StudentPackage(
            student_id=student.id,
            package_id=package.id,
            lesson_type_id=package.lesson_type_id,
            package_name=(
                package_name
                if package_name is not None
                else package.name
            ),
            currency=currency or package.currency,
            price_paid=(
                price_paid
                if price_paid is not None
                else package.price
            ),
            credits_granted=granted,
            credits_remaining=remaining,
            status=status or StudentPackageStatus.PENDING_PAYMENT,
            acquisition_idempotency_key=acquisition_idempotency_key,
            is_one_time=(
                is_one_time
                if is_one_time is not None
                else package.is_one_time
            ),
        )

        db_session.add(item)
        db_session.flush()

        return item

    return make_student_package


# ==================================================
# PAYMENT FACTORY
# ==================================================

@pytest.fixture
def payment_factory(db_session, student_package_factory, user_factory):
    sequence = count(1)

    def make_payment(
        *,
        student_package: StudentPackage | None = None,
        created_by: User | None = None,
        provider: PaymentProvider = PaymentProvider.PAYPAL,
        method: PaymentMethod = PaymentMethod.HOSTED_CHECKOUT,
        status: PaymentStatus = PaymentStatus.PENDING,
        amount: Decimal | None = None,
        currency: str | None = None,
        refunded_amount: Decimal = Decimal("0.00"),
        provider_reference: str | None = None,
        paid_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> Payment:
        number = next(sequence)

        student_package = (
            student_package
            or student_package_factory()
        )

        package_student = db_session.get(
            User,
            student_package.student_id,
        )

        created_by = (
            created_by
            or package_student
            or user_factory()
        )

        payment = Payment(
            student_package_id=student_package.id,
            created_by_id=created_by.id if created_by else None,
            provider=provider,
            method=method,
            status=status,
            amount=(
                amount
                if amount is not None
                else student_package.price_paid
            ),
            refunded_amount=refunded_amount,
            currency=currency or student_package.currency,
            provider_reference=provider_reference,
            idempotency_key=(
                    idempotency_key
                    or f"payment-idempotency-{number}"
            ),
            paid_at=paid_at,
        )

        db_session.add(payment)
        db_session.flush()

        return payment

    return make_payment


# ==================================================
# LESSON FACTORY
# ==================================================

@pytest.fixture
def lesson_factory(db_session, user_factory, lesson_type_factory):
    sequence = count(1)

    def make_lesson(
        *,
        student: User | None = None,
        created_by: User | None = None,
        lesson_type: LessonType | None = None,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        status: LessonStatus = LessonStatus.BOOKED,
    ) -> Lesson:
        number = next(sequence)

        student = student or user_factory()

        created_by = (
            created_by
            or user_factory(role=UserRole.ADMIN)
        )

        lesson_type = lesson_type or lesson_type_factory()

        start = (
            start_at
            or datetime(
            2030, 1, 1, 9, 0, tzinfo=timezone.utc,
        ) + timedelta(days=number)
        )

        end = (
            end_at
            or start + timedelta(minutes=lesson_type.duration_minutes)
        )

        lesson = Lesson(
            student_id=student.id,
            created_by_id=created_by.id,
            lesson_type_id=lesson_type.id,
            start_at=start,
            end_at=end,
            status=status,
        )

        db_session.add(lesson)
        db_session.flush()

        return lesson

    return make_lesson


# ==================================================
# OUTBOX FACTORY
# ==================================================

@pytest.fixture
def outbox_factory(db_session):
    sequence = count(1)

    def make_outbox(
        *,
        event_type: str = "test.event",
        event_key: str | None = None,
        payload: dict | None = None,
        max_attempts: int = 12,
    ) -> OutboxEvent:
        number = next(sequence)

        return enqueue_outbox_event(
            event_type,
            payload if payload is not None else {"number": number},
            event_key=event_key or f"test-event-{number}",
            aggregate_type="test",
            aggregate_id=number,
            max_attempts=max_attempts,
        )

    return make_outbox


# ==================================================
# NOTIFICATION FACTORY
# ==================================================

@pytest.fixture
def notification_factory(db_session):
    sequence = count(1)

    def make_notification(
        *,
        scheduled_at: datetime | None = None,
        available_at: datetime | None = None,
        max_attempts: int = 8,
        idempotency_key: str | None = None,
    ) -> Notification:
        number = next(sequence)

        notification = Notification(
            channel=NotificationChannel.EMAIL,
            recipient=f"recipient{number}@example.test",
            template_key="lesson.reminder",
            payload={"lesson_id": number},
            idempotency_key=(
                    idempotency_key
                    or f"notification-{number}"
            ),
            scheduled_at=scheduled_at,
            available_at=(
                    available_at
                    or datetime.now(timezone.utc) - timedelta(seconds=1)
            ),
            max_attempts=max_attempts,
        )

        db_session.add(notification)
        db_session.flush()

        return notification

    return make_notification


# ==================================================
# PAID PURCHASE FACTORY
# ==================================================

@pytest.fixture
def paid_purchase_factory(
    db_session,
    user_factory,
    package_factory,
    student_package_factory,
    payment_factory,
):
    sequence = count(1)

    def make_paid_purchase(
        *,
        price: Decimal = Decimal("500.00"),
        is_one_time: bool = False,
    ):
        from web.models.package import StudentPackageStatus
        from web.services.payment.processing import confirm_payment_success

        number = next(sequence)

        student = user_factory()
        catalog_package = package_factory(
            price=price,
            is_one_time=is_one_time,
        )

        student_package = student_package_factory(
            student=student,
            package=catalog_package,
            credits_granted=catalog_package.lesson_count,
            credits_remaining=0,
            price_paid=price,
            currency=catalog_package.currency,
            status=StudentPackageStatus.PENDING_PAYMENT,
        )

        payment = payment_factory(
            student_package=student_package,
            created_by=student,
            amount=price,
            currency=catalog_package.currency,
            idempotency_key=f"paid-purchase-{number}",
        )

        confirm_payment_success(
            payment_id=payment.id,
            provider_reference=f"provider-reference-{number}",
            idempotency_key=f"credit-grant-{number}",
        )

        db_session.flush()

        return student, catalog_package, student_package, payment

    return make_paid_purchase
