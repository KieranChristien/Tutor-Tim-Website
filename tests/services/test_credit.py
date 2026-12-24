from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from web import db
from web.models.lesson import LessonStatus
from web.models.package import (
    CreditTransaction,
    CreditTransactionSource,
    CreditTransactionType,
    StudentPackageStatus,
)
from web.models.user import UserRole
from web.services.credit import (
    IdempotencyKeyReuseError,
    PackageNotAvailableError,
    apply_credit_change,
)
from web.services.package.free import claim_free_package


def _free_active_package(user, package):
    return claim_free_package(
        student_id=user.id,
        package_id=package.id,
        idempotency_key=f"free-claim-for-{user.id}-{package.id}",
    )


def test_free_credit_grant_creates_ledger_transaction(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=0, lesson_count=3)
    student_package = _free_active_package(student, package)
    transaction = db.session.scalar(
        select(CreditTransaction).where(
            CreditTransaction.student_package_id == student_package.id,
        ),
    )
    assert transaction.amount == 3
    assert transaction.transaction_type == CreditTransactionType.GRANT_FREE_PACKAGE
    assert student_package.credits_granted == student_package.credits_remaining == 3
    assert student_package.status == StudentPackageStatus.ACTIVE


def test_booking_consumes_one_credit(
    user_factory,
    package_factory,
    lesson_type_factory,
    lesson_factory,
):
    student = user_factory()
    lesson_type = lesson_type_factory()
    package = package_factory(lesson_type=lesson_type, price=0, lesson_count=2)
    student_package = _free_active_package(student, package)
    lesson = lesson_factory(student=student, lesson_type=lesson_type)

    transaction = apply_credit_change(
        student_package.id,
        amount=-1,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        idempotency_key="book-one-credit",
        description="Book lesson",
        source=CreditTransactionSource.STUDENT,
        created_by_id=student.id,
        lesson_id=lesson.id,
    )
    assert transaction.amount == -1
    assert student_package.credits_remaining == 1
    assert student_package.status == StudentPackageStatus.ACTIVE


def test_duplicate_booking_key_returns_existing_transaction(
    user_factory, package_factory, lesson_type_factory, lesson_factory,
):
    student = user_factory()
    lesson_type = lesson_type_factory()
    package = package_factory(lesson_type=lesson_type, price=0, lesson_count=2)
    student_package = _free_active_package(student, package)
    lesson = lesson_factory(student=student, lesson_type=lesson_type)
    kwargs = dict(
        amount=-1,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        idempotency_key="booking-idempotency",
        description="Book lesson",
        source=CreditTransactionSource.STUDENT,
        created_by_id=student.id,
        lesson_id=lesson.id,
    )
    first = apply_credit_change(student_package.id, **kwargs)
    second = apply_credit_change(student_package.id, **kwargs)
    assert first.id == second.id
    assert student_package.credits_remaining == 1
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 2


def test_idempotency_key_reuse_for_different_operation_is_rejected(
    user_factory, package_factory, lesson_type_factory, lesson_factory,
):
    student = user_factory()
    lesson_type = lesson_type_factory()
    package = package_factory(lesson_type=lesson_type, price=0, lesson_count=3)
    student_package = _free_active_package(student, package)
    first_lesson = lesson_factory(student=student, lesson_type=lesson_type)
    second_lesson = lesson_factory(
        student=student,
        lesson_type=lesson_type,
        start_at=datetime(2031, 1, 1, 11, tzinfo=timezone.utc),
        end_at=datetime(2031, 1, 1, 12, tzinfo=timezone.utc),
    )
    common = dict(
        amount=-1,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        idempotency_key="reused-key",
        description="Book lesson",
        source=CreditTransactionSource.STUDENT,
        created_by_id=student.id,
    )
    apply_credit_change(student_package.id, lesson_id=first_lesson.id, **common)
    with pytest.raises(IdempotencyKeyReuseError):
        apply_credit_change(student_package.id, lesson_id=second_lesson.id, **common)


def test_booking_rejects_lesson_for_different_student(
    user_factory, package_factory, lesson_type_factory, lesson_factory,
):
    student = user_factory()
    other_student = user_factory()
    lesson_type = lesson_type_factory()
    package = package_factory(lesson_type=lesson_type, price=0)
    student_package = _free_active_package(student, package)
    lesson = lesson_factory(student=other_student, lesson_type=lesson_type)
    with pytest.raises(ValueError, match="do not belong together"):
        apply_credit_change(
            student_package.id,
            amount=-1,
            transaction_type=CreditTransactionType.BOOK_LESSON,
            idempotency_key="wrong-student-lesson",
            description="Book lesson",
            source=CreditTransactionSource.STUDENT,
            created_by_id=student.id,
            lesson_id=lesson.id,
        )


def test_eligible_cancelled_lesson_restores_one_credit(
    user_factory, package_factory, lesson_type_factory, lesson_factory,
):
    student = user_factory()
    lesson_type = lesson_type_factory()
    package = package_factory(lesson_type=lesson_type, price=0, lesson_count=2)
    student_package = _free_active_package(student, package)
    lesson = lesson_factory(student=student, lesson_type=lesson_type)
    apply_credit_change(
        student_package.id, amount=-1,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        idempotency_key="book-before-cancel", description="Book lesson",
        source=CreditTransactionSource.STUDENT, created_by_id=student.id,
        lesson_id=lesson.id,
    )
    now = datetime.now(timezone.utc)
    lesson.status = LessonStatus.CANCELLED
    lesson.cancelled_at = now
    lesson.credit_refund_eligible = True
    lesson.credit_refund_decided_at = now + timedelta(seconds=1)
    db.session.flush()

    refund = apply_credit_change(
        student_package.id, amount=1,
        transaction_type=CreditTransactionType.REFUND_LESSON,
        idempotency_key="restore-after-cancel", description="Refund cancelled lesson",
        source=CreditTransactionSource.STUDENT, created_by_id=student.id,
        lesson_id=lesson.id,
    )
    assert refund.amount == 1
    assert student_package.credits_remaining == 2


def test_ineligible_cancellation_cannot_restore_credit(
    user_factory, package_factory, lesson_type_factory, lesson_factory,
):
    student = user_factory()
    lesson_type = lesson_type_factory()
    package = package_factory(lesson_type=lesson_type, price=0, lesson_count=2)
    student_package = _free_active_package(student, package)
    lesson = lesson_factory(student=student, lesson_type=lesson_type)
    apply_credit_change(
        student_package.id, amount=-1,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        idempotency_key="book-late-cancel", description="Book lesson",
        source=CreditTransactionSource.STUDENT, created_by_id=student.id,
        lesson_id=lesson.id,
    )
    now = datetime.now(timezone.utc)
    lesson.status = LessonStatus.CANCELLED
    lesson.cancelled_at = now
    lesson.credit_refund_eligible = False
    lesson.credit_refund_decided_at = now + timedelta(seconds=1)
    db.session.flush()
    with pytest.raises(PackageNotAvailableError, match="does not qualify"):
        apply_credit_change(
            student_package.id, amount=1,
            transaction_type=CreditTransactionType.REFUND_LESSON,
            idempotency_key="should-not-restore", description="Refund lesson",
            source=CreditTransactionSource.STUDENT, created_by_id=student.id,
            lesson_id=lesson.id,
        )


def test_manual_adjustment_requires_admin(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=0)
    student_package = _free_active_package(student, package)
    with pytest.raises(ValueError, match="source cannot perform"):
        apply_credit_change(
            student_package.id, amount=1,
            transaction_type=CreditTransactionType.MANUAL,
            idempotency_key="student-manual-adjustment", description="Manual change",
            source=CreditTransactionSource.STUDENT, created_by_id=student.id,
        )


def test_admin_manual_positive_adjustment_increases_granted_and_remaining(
    user_factory, package_factory,
):
    student = user_factory()
    admin = user_factory(role=UserRole.ADMIN)
    package = package_factory(price=0)
    student_package = _free_active_package(student, package)
    old_granted = student_package.credits_granted
    apply_credit_change(
        student_package.id, amount=2,
        transaction_type=CreditTransactionType.MANUAL,
        idempotency_key="admin-adjustment-1", description="Additional credits",
        source=CreditTransactionSource.ADMIN, created_by_id=admin.id,
    )
    assert student_package.credits_granted == old_granted + 2
    assert student_package.credits_remaining == old_granted + 2


@pytest.mark.parametrize("amount", [0, True, 1.5])
def test_credit_change_rejects_zero_boolean_and_non_integer_amount(
    user_factory, package_factory, amount,
):
    student = user_factory()
    package = package_factory(price=0)
    student_package = _free_active_package(student, package)
    with pytest.raises(ValueError, match="non-zero integer"):
        apply_credit_change(
            student_package.id, amount=amount,
            transaction_type=CreditTransactionType.GRANT_FREE_PACKAGE,
            idempotency_key="invalid-amount", description="Invalid amount",
            source=CreditTransactionSource.STUDENT, created_by_id=student.id,
        )


def test_credit_change_rejects_overlong_idempotency_key(
    user_factory, package_factory,
):
    student = user_factory()
    package = package_factory(price=0)
    student_package = _free_active_package(student, package)
    with pytest.raises(ValueError, match="idempotency key"):
        apply_credit_change(
            student_package.id, amount=1,
            transaction_type=CreditTransactionType.GRANT_FREE_PACKAGE,
            idempotency_key="x" * 121, description="Grant",
            source=CreditTransactionSource.STUDENT, created_by_id=student.id,
        )


def test_cached_balance_is_reconciled_from_ledger(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=0, lesson_count=3)
    student_package = _free_active_package(student, package)
    student_package.credits_remaining = 1
    db.session.flush()
    # An idempotent retry runs reconciliation rather than repeating the grant.
    apply_credit_change(
        student_package.id, amount=3,
        transaction_type=CreditTransactionType.GRANT_FREE_PACKAGE,
        idempotency_key=f"free-package-grant:"
                        f"{__import__('hashlib').sha256(f'free-claim-for-{student.id}-{package.id}'.encode()).hexdigest()}",
        description="Free package credits granted.",
        source=CreditTransactionSource.STUDENT,
        created_by_id=student.id,
    )
    assert student_package.credits_remaining == 3


def test_credit_service_does_not_commit_caller_transaction(
    user_factory, package_factory,
):
    student = user_factory()
    package = package_factory(price=0)
    student_package = _free_active_package(student, package)
    apply_credit_change(
        student_package.id, amount=1,
        transaction_type=CreditTransactionType.MANUAL,
        idempotency_key="manual-invalid-source", description="Manual change",
        source=CreditTransactionSource.ADMIN,
        created_by_id=user_factory(role=UserRole.ADMIN).id,
    )
    db.session.rollback()
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 0


def test_unsuccessful_payment_package_cannot_receive_manual_adjustment(
    user_factory,
    package_factory,
    student_package_factory,
):
    student = user_factory()
    admin = user_factory(role=UserRole.ADMIN)
    package = package_factory()

    student_package = student_package_factory(
        student=student,
        package=package,
        status=StudentPackageStatus.UNSUCCESSFUL_PAYMENT,
        credits_remaining=0,
    )

    with pytest.raises(
            PackageNotAvailableError,
            match="unsuccessful-payment",
    ):
        apply_credit_change(
            student_package.id,
            amount=1,
            transaction_type=CreditTransactionType.MANUAL,
            idempotency_key="unsuccessful-package-adjustment",
            description="Attempted manual credit adjustment",
            source=CreditTransactionSource.ADMIN,
            created_by_id=admin.id,
        )

    assert student_package.status == StudentPackageStatus.UNSUCCESSFUL_PAYMENT
    assert student_package.credits_remaining == 0

    assert db.session.scalar(
        select(func.count()).select_from(CreditTransaction),
    ) == 0
