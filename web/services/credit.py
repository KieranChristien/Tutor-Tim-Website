
from sqlalchemy import func, select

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


class CreditError(Exception):
    """Base exception for credit operations."""


class InsufficientCreditsError(CreditError):
    pass


class StudentPackageNotFoundError(CreditError):
    pass


class PackageNotAvailableError(CreditError):
    pass


class CreditBalanceInvariantError(CreditError):
    pass


class CreditConflictError(CreditError):
    pass


class IdempotencyKeyReuseError(CreditError):
    pass


class DuplicateCreditOperationError(CreditError):
    pass


def _validate_actor(source, created_by_id, package, transaction_type):
    """Validate the actor and permitted transaction source."""

    actor_required = source in {
        TransactionSource.ADMIN,
        TransactionSource.STUDENT,
    }

    if actor_required != (created_by_id is not None):
        raise ValueError("Invalid transaction actor.")

    if source == TransactionSource.ADMIN:
        actor = db.session.get(User, created_by_id)

        if actor is None or actor.role != UserRole.ADMIN:
            raise ValueError("An administrator is required.")

    elif source == TransactionSource.STUDENT:
        actor = db.session.get(User, created_by_id)

        if (
            actor is None
            or actor.role != UserRole.STUDENT
            or created_by_id != package.student_id
            or transaction_type != CreditTransactionType.BOOK_LESSON
        ):
            raise ValueError("Invalid student credit operation.")

    elif source == TransactionSource.PAYMENT_PROVIDER:
        if transaction_type not in {
            CreditTransactionType.PURCHASE_PACKAGE,
            CreditTransactionType.REFUND_PACKAGE,
        }:
            raise ValueError("Invalid payment-provider operation.")

    elif transaction_type == CreditTransactionType.MANUAL:
        raise ValueError("Manual adjustments require an administrator.")


def _get_ledger_balance(student_package_id: int) -> int:
    """Calculate the authoritative balance from the credit ledger."""

    result = db.session.scalar(
        select(
            func.coalesce(func.sum(CreditTransaction.amount), 0)
        ).where(
            CreditTransaction.student_package_id == student_package_id
        )
    )

    return int(result or 0)


def apply_credit_change(
    student_package_id: int,
    *,
    amount: int,
    transaction_type: CreditTransactionType,
    idempotency_key: str,
    description: str,
    source: TransactionSource = TransactionSource.SYSTEM,
    created_by_id: int | None = None,
    lesson_id: int | None = None,
) -> CreditTransaction:
    """
    Atomically change a student's package balance and record the
    corresponding ledger transaction.

    This function never commits. The calling operation owns the
    transaction boundary.

    Supported operations:
        PURCHASE_PACKAGE
        BOOK_LESSON
        REFUND_LESSON
        REFUND_PACKAGE
        MANUAL

    All operations lock the StudentPackage row before calculating
    or changing its balance.
    """

    if (
        not isinstance(amount, int)
        or isinstance(amount, bool)
        or amount == 0
    ):
        raise ValueError("Credit amount must be a non-zero integer.")

    if not idempotency_key or len(idempotency_key) > 120:
        raise ValueError("Invalid idempotency key.")

    if not description or len(description) > 500:
        raise ValueError("A valid transaction description is required.")

    # --------------------------------------------------
    # 1. Lock the purchased package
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

    # --------------------------------------------------
    # 2. Check for an identical previous operation
    # --------------------------------------------------

    existing = db.session.scalar(
        select(CreditTransaction).where(
            CreditTransaction.idempotency_key == idempotency_key
        )
    )

    if existing is not None:

        identical = (
            existing.student_package_id == student_package_id
            and existing.amount == amount
            and existing.transaction_type == transaction_type
            and existing.source == source
            and existing.created_by_id == created_by_id
            and existing.lesson_id == lesson_id
        )

        if not identical:
            raise IdempotencyKeyReuseError(
                "This idempotency key belongs to another operation."
            )

        # Reconcile the stored balance even on retries.
        balance = _get_ledger_balance(student_package_id)

        if balance < 0 or balance > package.credits_granted:
            raise CreditBalanceInvariantError(
                "The credit ledger contains an invalid balance."
            )

        package.credits_remaining = balance

        if package.status not in {
            StudentPackageStatus.PENDING_PAYMENT,
            StudentPackageStatus.REFUNDED,
        }:
            package.status = (
                StudentPackageStatus.ACTIVE
                if balance > 0
                else StudentPackageStatus.EXHAUSTED
            )

        db.session.flush()
        return existing

    # --------------------------------------------------
    # 3. Validate actor
    # --------------------------------------------------

    _validate_actor(
        source,
        created_by_id,
        package,
        transaction_type,
    )

    # --------------------------------------------------
    # 4. Recalculate the current balance from the ledger
    # --------------------------------------------------

    current_balance = _get_ledger_balance(student_package_id)

    if (
        current_balance < 0
        or current_balance > package.credits_granted
    ):
        raise CreditBalanceInvariantError(
            "The credit ledger and granted balance are inconsistent."
        )

    if package.status in {
        StudentPackageStatus.PENDING_PAYMENT,
        StudentPackageStatus.REFUNDED,
    }:
        if current_balance != 0:
            raise CreditBalanceInvariantError(
                "An inactive package contains remaining credits."
            )

        current_status = package.status

    else:
        current_status = (
            StudentPackageStatus.ACTIVE
            if current_balance > 0
            else StudentPackageStatus.EXHAUSTED
        )

    # --------------------------------------------------
    # 5. Load the lesson when required
    # --------------------------------------------------

    lesson = None

    lesson_operations = {
        CreditTransactionType.BOOK_LESSON,
        CreditTransactionType.REFUND_LESSON,
    }

    if transaction_type in lesson_operations:

        if lesson_id is None:
            raise ValueError("This operation requires a lesson.")

        lesson = db.session.scalar(
            select(Lesson)
            .where(Lesson.id == lesson_id)
            .with_for_update()
        )

        if lesson is None:
            raise ValueError("The lesson could not be found.")

        if (
            lesson.student_id != package.student_id
            or lesson.lesson_type_id != package.lesson_type_id
        ):
            raise ValueError(
                "The lesson and package do not belong together."
            )

    elif lesson_id is not None:
        raise ValueError(
            "This operation must not reference a lesson."
        )

    # --------------------------------------------------
    # 6. Prevent duplicate package-level operations
    # --------------------------------------------------

    package_operations = {
        CreditTransactionType.PURCHASE_PACKAGE,
        CreditTransactionType.REFUND_PACKAGE,
    }

    if transaction_type in package_operations:

        duplicate = db.session.scalar(
            select(CreditTransaction).where(
                CreditTransaction.student_package_id
                == student_package_id,
                CreditTransaction.transaction_type
                == transaction_type,
            )
        )

        if duplicate is not None:
            raise DuplicateCreditOperationError(
                "This package operation has already been recorded."
            )

    # --------------------------------------------------
    # 7. Validate and calculate the operation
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

    elif transaction_type == CreditTransactionType.BOOK_LESSON:

        if amount != -1:
            raise ValueError("A lesson booking must consume one credit.")

        if lesson.status != LessonStatus.BOOKED:
            raise ValueError("Only booked lessons can consume credits.")

        if current_status != StudentPackageStatus.ACTIVE:
            raise PackageNotAvailableError(
                "This package is not available for booking."
            )

        duplicate = db.session.scalar(
            select(CreditTransaction).where(
                CreditTransaction.lesson_id == lesson_id,
                CreditTransaction.transaction_type
                == CreditTransactionType.BOOK_LESSON,
            )
        )

        if duplicate is not None:
            raise DuplicateCreditOperationError(
                "This lesson has already consumed a credit."
            )

    elif transaction_type == CreditTransactionType.REFUND_LESSON:

        if amount != 1:
            raise ValueError("A lesson refund must restore one credit.")

        if current_status not in {
            StudentPackageStatus.ACTIVE,
            StudentPackageStatus.EXHAUSTED,
        }:
            raise PackageNotAvailableError(
                "This package cannot receive a lesson refund."
            )

        if lesson.status != LessonStatus.CANCELLED:
            raise ValueError(
                "Credits can only be refunded for cancelled lessons."
            )

        original = db.session.scalar(
            select(CreditTransaction).where(
                CreditTransaction.student_package_id
                == student_package_id,
                CreditTransaction.lesson_id == lesson_id,
                CreditTransaction.transaction_type
                == CreditTransactionType.BOOK_LESSON,
            )
        )

        if original is None or original.amount != -1:
            raise ValueError(
                "There is no matching lesson-credit deduction to refund."
            )

        duplicate = db.session.scalar(
            select(CreditTransaction).where(
                CreditTransaction.lesson_id == lesson_id,
                CreditTransaction.transaction_type
                == CreditTransactionType.REFUND_LESSON,
            )
        )

        if duplicate is not None:
            raise DuplicateCreditOperationError(
                "This lesson credit has already been refunded."
            )

    elif transaction_type == CreditTransactionType.REFUND_PACKAGE:

        if current_balance <= 0:
            raise InsufficientCreditsError(
                "There are no remaining credits to refund."
            )

        if amount != -current_balance:
            raise ValueError(
                "A package refund must remove the entire remaining balance."
            )

        if current_status not in {
            StudentPackageStatus.ACTIVE,
            StudentPackageStatus.EXHAUSTED,
        }:
            raise PackageNotAvailableError(
                "This package cannot be refunded."
            )

    elif transaction_type == CreditTransactionType.MANUAL:

        if source != TransactionSource.ADMIN:
            raise ValueError(
                "Manual adjustments require administrator authorisation."
            )

        if current_status in {
            StudentPackageStatus.PENDING_PAYMENT,
            StudentPackageStatus.REFUNDED,
        }:
            raise PackageNotAvailableError(
                "This package cannot be manually adjusted."
            )

        # An additional manual grant increases the total
        # number of credits granted to this package.
        if amount > 0:
            new_granted += amount

    else:
        raise ValueError("Unsupported credit transaction type.")

    # --------------------------------------------------
    # 8. Enforce balance invariants
    # --------------------------------------------------

    if new_balance < 0:
        raise InsufficientCreditsError(
            "The package does not have enough credits."
        )

    if new_balance > new_granted:
        raise CreditBalanceInvariantError(
            "The remaining balance cannot exceed granted credits."
        )

    # --------------------------------------------------
    # 9. Update the package balance and status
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
    # 10. Record the ledger transaction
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

    # Flush both changes within the same database transaction.
    db.session.flush()

    return transaction
