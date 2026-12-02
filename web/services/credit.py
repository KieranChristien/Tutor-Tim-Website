
from __future__ import annotations

from enum import StrEnum
from typing import TypeVar

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from web import db
from web.models.lesson import Lesson, LessonStatus
from web.models.package import (
    CreditTransaction,
    CreditTransactionType,
    StudentPackage,
    StudentPackageStatus,
    TransactionSource,
)
from web.models.user import User, UserRole


EnumT = TypeVar("EnumT", bound=StrEnum)


class CreditError(Exception):
    """Base exception for credit operations."""


class InsufficientCreditsError(CreditError):
    """Raised when an operation would make the package balance negative."""


class StudentPackageNotFoundError(CreditError):
    """Raised when the requested student package does not exist."""


class PackageNotAvailableError(CreditError):
    """Raised when the package's current state does not permit an operation."""


class CreditBalanceInvariantError(CreditError):
    """Raised when the ledger and package balance violate credit invariants."""


class CreditConflictError(CreditError):
    """Reserved for application-level credit concurrency conflicts."""


class IdempotencyKeyReuseError(CreditError):
    """Raised when an idempotency key is reused for a different operation."""


class DuplicateCreditOperationError(CreditError):
    """Raised when the same logical credit operation has already occurred."""


_ALLOWED_OPERATIONS_BY_SOURCE = {
    TransactionSource.STUDENT: {
        CreditTransactionType.BOOK_LESSON,
        CreditTransactionType.REFUND_LESSON,
    },
    TransactionSource.ADMIN: {
        CreditTransactionType.BOOK_LESSON,
        CreditTransactionType.REFUND_LESSON,
        CreditTransactionType.MANUAL,
    },
    TransactionSource.SYSTEM: {
        CreditTransactionType.BOOK_LESSON,
        CreditTransactionType.REFUND_LESSON,
    },
    TransactionSource.PAYMENT_PROVIDER: {
        CreditTransactionType.PURCHASE_PACKAGE,
        CreditTransactionType.REFUND_PACKAGE,
    },
}

_PENDING_OR_REFUNDED_STATUSES = {
    StudentPackageStatus.PENDING_PAYMENT,
    StudentPackageStatus.REFUNDED,
}

_LESSON_OPERATIONS = {
    CreditTransactionType.BOOK_LESSON,
    CreditTransactionType.REFUND_LESSON,
}

_PACKAGE_OPERATIONS = {
    CreditTransactionType.PURCHASE_PACKAGE,
    CreditTransactionType.REFUND_PACKAGE,
}


def _coerce_enum(
    value: EnumT | str,
    enum_type: type[EnumT],
    field_name: str,
) -> EnumT:
    """Accept an enum member or one of its persisted string values."""

    if isinstance(value, enum_type):
        return value

    try:
        return enum_type(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field_name}.") from exc


def _validate_positive_id(value: int, field_name: str) -> None:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value <= 0
    ):
        raise ValueError(f"{field_name} must be a positive integer.")


def _validate_actor(
    source: TransactionSource,
    created_by_id: int | None,
    package: StudentPackage,
    transaction_type: CreditTransactionType,
) -> None:
    """Validate that the source is allowed to perform this operation.

    Allowed operations:
      * STUDENT: book a lesson or receive an eligible lesson-credit refund.
      * ADMIN: book/refund a lesson or make a manual adjustment.
      * SYSTEM: perform automated lesson booking/refund operations.
      * PAYMENT_PROVIDER: confirm a package purchase/refund.

    A payment workflow must verify the provider event and update the matching
    Payment record before calling this service. CreditTransaction currently
    has no payment_id/provider_event_id column, so this service cannot verify
    an external payment or refund webhook itself.
    """

    allowed_operations = _ALLOWED_OPERATIONS_BY_SOURCE.get(source)
    if allowed_operations is None or transaction_type not in allowed_operations:
        raise ValueError(
            "This transaction source cannot perform this operation."
        )

    actor_required = source in {
        TransactionSource.ADMIN,
        TransactionSource.STUDENT,
    }

    if actor_required != (created_by_id is not None):
        raise ValueError("Invalid transaction actor.")

    if not actor_required:
        return

    actor = db.session.scalar(
        select(User)
        .where(User.id == created_by_id)
        .execution_options(populate_existing=True)
    )

    if actor is None or not actor.is_active:
        raise ValueError("The transaction actor is missing or inactive.")

    if source == TransactionSource.ADMIN:
        if actor.role != UserRole.ADMIN:
            raise ValueError("An active administrator is required.")
        return

    if source == TransactionSource.STUDENT:
        if (
            actor.role != UserRole.STUDENT
            or actor.id != package.student_id
        ):
            raise ValueError(
                "The student may only change credits on their own package."
            )


def _get_ledger_balance(student_package_id: int) -> int:
    """Return the authoritative balance calculated from the credit ledger."""

    result = db.session.scalar(
        select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
            CreditTransaction.student_package_id == student_package_id
        )
    )

    return int(result or 0)


def _get_current_package_status(
    package: StudentPackage,
    ledger_balance: int,
) -> StudentPackageStatus:
    """Validate ledger state and derive the package's usable status."""

    if ledger_balance < 0 or ledger_balance > package.credits_granted:
        raise CreditBalanceInvariantError(
            "The credit ledger balance is outside the package's granted limit."
        )

    if package.status in _PENDING_OR_REFUNDED_STATUSES:
        if ledger_balance != 0:
            raise CreditBalanceInvariantError(
                "A pending-payment or refunded package contains ledger credits."
            )
        return package.status

    return (
        StudentPackageStatus.ACTIVE
        if ledger_balance > 0
        else StudentPackageStatus.EXHAUSTED
    )


def _reconcile_package_from_ledger(
    package: StudentPackage,
) -> int:
    """Synchronise the cached balance/status with the authoritative ledger."""

    balance = _get_ledger_balance(package.id)

    if balance < 0 or balance > package.credits_granted:
        raise CreditBalanceInvariantError(
            "The credit ledger and granted balance are inconsistent."
        )

    if package.status in _PENDING_OR_REFUNDED_STATUSES:
        if balance != 0:
            raise CreditBalanceInvariantError(
                "A pending-payment or refunded package contains ledger credits."
            )
        # Preserve these states; a zero balance alone cannot distinguish them.
    else:
        package.status = (
            StudentPackageStatus.ACTIVE
            if balance > 0
            else StudentPackageStatus.EXHAUSTED
        )

    package.credits_remaining = balance
    return balance


def _has_unresolved_lessons(student_package_id: int) -> bool:
    """Return whether this package backs a lesson whose credit outcome is open.

    A booked lesson remains unresolved. A cancelled lesson is unresolved if
    its refund decision has not been recorded, or if it was deemed eligible
    but its credit has not yet been restored. A cancelled lesson that was
    correctly deemed ineligible (for example, a late cancellation) does not
    block a package refund.

    This query deliberately joins through the original BOOK_LESSON ledger
    entry because Lesson does not directly store the package used to book it.
    """

    booking_tx = aliased(CreditTransaction)
    refund_tx = aliased(CreditTransaction)

    unresolved_lesson_id = db.session.scalar(
        select(Lesson.id)
        .join(
            booking_tx,
            booking_tx.lesson_id == Lesson.id,
        )
        .outerjoin(
            refund_tx,
            and_(
                refund_tx.student_package_id == student_package_id,
                refund_tx.lesson_id == Lesson.id,
                refund_tx.transaction_type
                == CreditTransactionType.REFUND_LESSON,
            ),
        )
        .where(
            booking_tx.student_package_id == student_package_id,
            booking_tx.transaction_type == CreditTransactionType.BOOK_LESSON,
            or_(
                Lesson.status == LessonStatus.BOOKED,
                and_(
                    Lesson.status == LessonStatus.CANCELLED,
                    or_(
                        # A cancelled lesson must have a recorded decision.
                        Lesson.credit_refund_decided_at.is_(None),
                        # Eligible credits must actually be restored first.
                        and_(
                            Lesson.credit_refund_eligible.is_(True),
                            refund_tx.id.is_(None),
                        ),
                    ),
                ),
            ),
        )
        .limit(1)
    )

    return unresolved_lesson_id is not None


def _find_existing_idempotent_transaction(
    idempotency_key: str,
) -> CreditTransaction | None:
    return db.session.scalar(
        select(CreditTransaction).where(
            CreditTransaction.idempotency_key == idempotency_key
        )
    )


def _validate_idempotent_retry(
    existing: CreditTransaction,
    *,
    package: StudentPackage,
    amount: int,
    transaction_type: CreditTransactionType,
    source: TransactionSource,
    created_by_id: int | None,
    lesson_id: int | None,
) -> None:
    """Ensure a repeated key represents exactly the same logical operation."""

    identical = (
        existing.student_package_id == package.id
        and existing.amount == amount
        and existing.transaction_type == transaction_type
        and existing.source == source
        and existing.created_by_id == created_by_id
        and existing.lesson_id == lesson_id
    )

    if not identical:
        raise IdempotencyKeyReuseError(
            "This idempotency key belongs to a different credit operation."
        )


def apply_credit_change(
    student_package_id: int,
    *,
    amount: int,
    transaction_type: CreditTransactionType | str,
    idempotency_key: str,
    description: str,
    source: TransactionSource | str,
    created_by_id: int | None = None,
    lesson_id: int | None = None,
) -> CreditTransaction:
    """Apply one atomic package-credit operation and append its ledger entry.

    Supported transaction types:
        PURCHASE_PACKAGE  - grants the package's initial credits.
        BOOK_LESSON       - consumes one credit for a booked lesson.
        REFUND_LESSON     - restores one credit for an eligible cancellation.
        REFUND_PACKAGE    - removes all currently unused credits.
        MANUAL            - administrator-only credit adjustment.

    For REFUND_LESSON, the cancellation service must first set
    Lesson.credit_refund_eligible and Lesson.credit_refund_decided_at using
    the current TutorSetting.credit_refund_notice_hours policy. This service
    enforces the recorded decision; it does not calculate the notice period.

    Lock order is always StudentPackage first, then Lesson. Any cancellation
    or booking service that locks both rows must follow the same order to
    reduce deadlocks and protect package refunds from racing lesson changes.

    This function flushes but never commits. The caller owns the transaction
    boundary and must roll back the session if an exception (including a DB
    constraint/unique violation) escapes.

    Production should use a database with real row-level locking, such as
    PostgreSQL. SQLite does not provide equivalent SELECT FOR UPDATE locking.
    """

    # --------------------------------------------------
    # 0. Validate and normalise inputs
    # --------------------------------------------------

    _validate_positive_id(student_package_id, "student_package_id")

    if (
        not isinstance(amount, int)
        or isinstance(amount, bool)
        or amount == 0
    ):
        raise ValueError("Credit amount must be a non-zero integer.")

    transaction_type = _coerce_enum(
        transaction_type,
        CreditTransactionType,
        "transaction type",
    )
    source = _coerce_enum(source, TransactionSource, "transaction source")

    if (
        not isinstance(idempotency_key, str)
        or not idempotency_key.strip()
        or len(idempotency_key) > 120
    ):
        raise ValueError(
            "A valid idempotency key of at most 120 characters is required."
        )

    if (
        not isinstance(description, str)
        or not description.strip()
        or len(description) > 500
    ):
        raise ValueError(
            "A valid description of at most 500 characters is required."
        )

    if created_by_id is not None:
        _validate_positive_id(created_by_id, "created_by_id")

    if lesson_id is not None:
        _validate_positive_id(lesson_id, "lesson_id")

    # --------------------------------------------------
    # 1. Lock the student package
    # --------------------------------------------------

    package = db.session.scalar(
        select(StudentPackage)
        .where(StudentPackage.id == student_package_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if package is None:
        raise StudentPackageNotFoundError(
            "The student package could not be found."
        )

    # Validate authorisation before looking up an idempotency key. A retry
    # must not bypass current actor/source validation.
    _validate_actor(
        source,
        created_by_id,
        package,
        transaction_type,
    )

    # --------------------------------------------------
    # 2. Return an identical prior operation safely
    # --------------------------------------------------

    existing = _find_existing_idempotent_transaction(idempotency_key)

    if existing is not None:
        _validate_idempotent_retry(
            existing,
            package=package,
            amount=amount,
            transaction_type=transaction_type,
            source=source,
            created_by_id=created_by_id,
            lesson_id=lesson_id,
        )

        # Reconcile cached columns even on a retry. Pending/refunded packages
        # must still have a zero ledger balance.
        _reconcile_package_from_ledger(package)
        db.session.flush()
        return existing

    # --------------------------------------------------
    # 3. Recalculate the authoritative current balance
    # --------------------------------------------------

    current_balance = _get_ledger_balance(student_package_id)
    current_status = _get_current_package_status(package, current_balance)

    # Keep the cached balance/status consistent before validating the change.
    package.credits_remaining = current_balance
    if package.status not in _PENDING_OR_REFUNDED_STATUSES:
        package.status = current_status

    # --------------------------------------------------
    # 4. Load and lock a lesson when the operation needs one
    # --------------------------------------------------

    lesson = None

    if transaction_type in _LESSON_OPERATIONS:
        if lesson_id is None:
            raise ValueError("This transaction type requires a lesson_id.")

        lesson = db.session.scalar(
            select(Lesson)
            .where(Lesson.id == lesson_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if lesson is None:
            raise ValueError("The lesson could not be found.")

        if (
            lesson.student_id != package.student_id
            or lesson.lesson_type_id != package.lesson_type_id
        ):
            raise ValueError("The lesson and package do not belong together.")

    elif lesson_id is not None:
        raise ValueError("This transaction type must not reference a lesson.")

    # --------------------------------------------------
    # 5. Reject duplicate package-level operations
    # --------------------------------------------------

    if transaction_type in _PACKAGE_OPERATIONS:
        duplicate_package_operation = db.session.scalar(
            select(CreditTransaction.id)
            .where(
                CreditTransaction.student_package_id == student_package_id,
                CreditTransaction.transaction_type == transaction_type,
            )
            .limit(1)
        )

        if duplicate_package_operation is not None:
            raise DuplicateCreditOperationError(
                "This package operation has already been recorded."
            )

    # --------------------------------------------------
    # 6. Validate the requested operation and calculate the new balance
    # --------------------------------------------------

    new_granted = package.credits_granted
    new_balance = current_balance + amount

    if transaction_type == CreditTransactionType.PURCHASE_PACKAGE:
        if current_status != StudentPackageStatus.PENDING_PAYMENT:
            raise PackageNotAvailableError(
                "This package is not awaiting payment."
            )

        if amount != package.credits_granted or amount <= 0:
            raise ValueError(
                "The purchase amount must equal the package's granted credits."
            )

        # The caller must only use PAYMENT_PROVIDER after verifying payment
        # and updating the matching Payment record.

    elif transaction_type == CreditTransactionType.BOOK_LESSON:
        if amount != -1:
            raise ValueError("A lesson booking must consume exactly one credit.")

        if lesson.status != LessonStatus.BOOKED:
            raise ValueError("Only booked lessons can consume credits.")

        if (
            lesson.credit_refund_eligible
            or lesson.credit_refund_decided_at is not None
        ):
            raise CreditBalanceInvariantError(
                "A booked lesson cannot already have a cancellation refund decision."
            )

        if current_status != StudentPackageStatus.ACTIVE:
            raise PackageNotAvailableError(
                "This package is not available for lesson bookings."
            )

        duplicate_booking = db.session.scalar(
            select(CreditTransaction.id)
            .where(
                CreditTransaction.lesson_id == lesson_id,
                CreditTransaction.transaction_type
                == CreditTransactionType.BOOK_LESSON,
            )
            .limit(1)
        )

        if duplicate_booking is not None:
            raise DuplicateCreditOperationError(
                "This lesson has already consumed a credit."
            )

    elif transaction_type == CreditTransactionType.REFUND_LESSON:
        if amount != 1:
            raise ValueError("A lesson refund must restore exactly one credit.")

        if current_status not in {
            StudentPackageStatus.ACTIVE,
            StudentPackageStatus.EXHAUSTED,
        }:
            raise PackageNotAvailableError(
                "This package cannot receive a lesson-credit refund."
            )

        if lesson.status != LessonStatus.CANCELLED:
            raise ValueError(
                "A lesson credit can only be refunded after cancellation."
            )

        if lesson.cancelled_at is None:
            raise CreditBalanceInvariantError(
                "The cancelled lesson has no cancellation timestamp."
            )

        if lesson.credit_refund_decided_at is None:
            raise CreditBalanceInvariantError(
                "The cancelled lesson has no recorded credit-refund decision."
            )

        if not lesson.credit_refund_eligible:
            raise PackageNotAvailableError(
                "This cancellation does not qualify for a credit refund."
            )

        original_booking = db.session.scalar(
            select(CreditTransaction.id)
            .where(
                CreditTransaction.student_package_id == student_package_id,
                CreditTransaction.lesson_id == lesson_id,
                CreditTransaction.transaction_type
                == CreditTransactionType.BOOK_LESSON,
                CreditTransaction.amount == -1,
            )
            .limit(1)
        )

        if original_booking is None:
            raise ValueError(
                "No matching lesson-credit deduction exists for this package."
            )

        duplicate_refund = db.session.scalar(
            select(CreditTransaction.id)
            .where(
                CreditTransaction.lesson_id == lesson_id,
                CreditTransaction.transaction_type
                == CreditTransactionType.REFUND_LESSON,
            )
            .limit(1)
        )

        if duplicate_refund is not None:
            raise DuplicateCreditOperationError(
                "This lesson credit has already been refunded."
            )

    elif transaction_type == CreditTransactionType.REFUND_PACKAGE:
        if current_status not in {
            StudentPackageStatus.ACTIVE,
            StudentPackageStatus.EXHAUSTED,
        }:
            raise PackageNotAvailableError(
                "This package cannot be refunded in its current state."
            )

        if current_balance <= 0:
            raise InsufficientCreditsError(
                "There are no remaining credits to refund."
            )

        if amount != -current_balance:
            raise ValueError(
                "A package refund must remove the entire remaining credit balance."
            )

        if _has_unresolved_lessons(student_package_id):
            raise PackageNotAvailableError(
                "Resolve booked lessons, record every cancellation refund decision, "
                "and process all eligible lesson-credit refunds before refunding "
                "this package."
            )

        # The caller must only use PAYMENT_PROVIDER after verifying the external
        # refund and updating the matching Payment record.

    elif transaction_type == CreditTransactionType.MANUAL:
        if source != TransactionSource.ADMIN:
            raise ValueError("Manual adjustments require an administrator.")

        if current_status in _PENDING_OR_REFUNDED_STATUSES:
            raise PackageNotAvailableError(
                "A pending-payment or refunded package cannot be adjusted."
            )

        # A positive manual grant increases lifetime granted credits. A
        # negative adjustment reduces available credits, not total granted.
        if amount > 0:
            new_granted += amount

    else:
        raise ValueError("Unsupported credit transaction type.")

    # --------------------------------------------------
    # 7. Enforce package balance invariants
    # --------------------------------------------------

    if new_balance < 0:
        raise InsufficientCreditsError(
            "The package does not have enough credits."
        )

    if new_balance > new_granted:
        raise CreditBalanceInvariantError(
            "The remaining balance cannot exceed the total granted credits."
        )

    if (
        transaction_type == CreditTransactionType.REFUND_PACKAGE
        and new_balance != 0
    ):
        raise CreditBalanceInvariantError(
            "A refunded package must have a zero remaining balance."
        )

    # --------------------------------------------------
    # 8. Update the cached package balance and status
    # --------------------------------------------------

    package.credits_granted = new_granted
    package.credits_remaining = new_balance

    if transaction_type == CreditTransactionType.REFUND_PACKAGE:
        package.status = StudentPackageStatus.REFUNDED
    else:
        package.status = (
            StudentPackageStatus.ACTIVE
            if new_balance > 0
            else StudentPackageStatus.EXHAUSTED
        )

    # --------------------------------------------------
    # 9. Append the immutable ledger transaction
    # --------------------------------------------------

    transaction = CreditTransaction(
        student_package_id=student_package_id,
        created_by_id=created_by_id,
        lesson_id=lesson_id,
        idempotency_key=idempotency_key,
        amount=amount,
        source=source,
        transaction_type=transaction_type,
        description=description,
    )

    db.session.add(transaction)

    # Flush both changes in the caller's transaction. Do not commit here.
    db.session.flush()

    return transaction
