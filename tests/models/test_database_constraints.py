from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from web import db
from web.constants.currencies import BASE_CURRENCY
from web.models.auth import AuthToken, AuthTokenPurpose
from web.models.calendar import CalendarConnection, CalendarProvider
from web.models.notification import (
    Notification,
    NotificationChannel,
    NotificationStatus,
)
from web.models.outbox import OutboxStatus
from web.models.package import StudentPackageStatus
from web.models.payment import (
    PaymentRefund,
    PaymentRefundStatus,
    PaymentStatus,
)
from web.models.review import Review, ReviewModerationStatus


def test_user_name_must_not_be_blank(user_factory):
    student = user_factory()
    student.name = "   "
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_user_email_must_be_normalized(user_factory):
    student = user_factory()
    student.email = "UPPER@example.test"
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_package_currency_must_be_uppercase(package_factory):
    package = package_factory()
    package.currency = BASE_CURRENCY.lower()
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_package_lesson_count_must_be_positive(package_factory):
    package = package_factory()
    package.lesson_count = 0
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_student_package_balance_must_not_exceed_granted(student_package_factory):
    package = student_package_factory(
        status=StudentPackageStatus.ACTIVE, credits_granted=3, credits_remaining=3,
    )
    package.credits_remaining = 4
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_student_package_active_status_requires_positive_balance(
    student_package_factory,
):
    package = student_package_factory(
        status=StudentPackageStatus.ACTIVE, credits_granted=3, credits_remaining=3,
    )
    package.credits_remaining = 0
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_payment_currency_must_be_uppercase(student_package_factory, payment_factory):
    payment = payment_factory(student_package=student_package_factory())
    payment.currency = BASE_CURRENCY.lower()
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_payment_amount_must_be_positive(student_package_factory, payment_factory):
    payment = payment_factory(student_package=student_package_factory())
    payment.amount = Decimal("0.00")
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_only_one_active_payment_can_exist_for_a_student_package(
    student_package_factory, payment_factory,
):
    student_package = student_package_factory()
    payment_factory(student_package=student_package, idempotency_key="active-payment-1")
    with pytest.raises(IntegrityError):
        payment_factory(
            student_package=student_package,
            idempotency_key="active-payment-2",
        )
    db.session.rollback()


def test_payment_status_requires_paid_at_for_success(
    student_package_factory,
    payment_factory,
):
    payment = payment_factory(student_package=student_package_factory())
    payment.status = PaymentStatus.SUCCEEDED
    payment.paid_at = None
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_refund_succeeded_status_requires_timestamp(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    refund = PaymentRefund(
        payment_id=payment.id,
        provider=payment.provider,
        idempotency_key="invalid-refund-status",
        amount=Decimal("10.00"),
        currency=payment.currency,
        status=PaymentRefundStatus.SUCCEEDED,
        succeeded_at=None,
    )
    db.session.add(refund)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_refund_timestamp_must_not_precede_creation(paid_purchase_factory):
    _, _, _, payment = paid_purchase_factory()
    now = datetime.now(timezone.utc)
    refund = PaymentRefund(
        payment_id=payment.id,
        provider=payment.provider,
        idempotency_key="invalid-refund-chronology",
        amount=Decimal("10.00"),
        currency=payment.currency,
        status=PaymentRefundStatus.SUCCEEDED,
        created_at=now,
        succeeded_at=now - timedelta(seconds=1),
    )
    db.session.add(refund)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_outbox_processing_status_requires_complete_lease_fields(outbox_factory):
    event = outbox_factory()
    event.status = OutboxStatus.PROCESSING
    # Missing lease_owner/token/expiry must violate the lease-state constraint.
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_notification_sent_status_requires_sent_timestamp(user_factory, db_session):
    notification = Notification(
        user_id=user_factory().id,
        channel=NotificationChannel.EMAIL,
        recipient="student@example.test",
        template_key="lesson.reminder",
        payload={},
        idempotency_key="missing-sent-timestamp",
        status=NotificationStatus.SENT,
        sent_at=None,
    )
    db_session.add(notification)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_calendar_email_must_be_lowercase(db_session):
    connection = CalendarConnection(
        provider=CalendarProvider.GOOGLE,
        google_account_email="UPPER@example.test",
        google_calendar_id="primary",
        refresh_token_encrypted="encrypted-test-token",
        scopes=[],
    )
    db_session.add(connection)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_review_rating_must_be_between_one_and_five(user_factory, db_session):
    student = user_factory()
    review = Review(
        student_id=student.id,
        rating=6,
        body="A review",
        moderation_status=ReviewModerationStatus.PENDING,
    )
    db_session.add(review)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_auth_token_expiry_must_follow_creation(user_factory, db_session):
    student = user_factory()
    now = datetime.now(timezone.utc)
    token = AuthToken(
        user_id=student.id,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
        token_hash="a" * 64,
        created_at=now,
        expires_at=now - timedelta(seconds=1),
    )
    db_session.add(token)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
