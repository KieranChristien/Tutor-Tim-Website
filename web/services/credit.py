from sqlalchemy import case, select, update

from web import db
from web.models.lesson import Lesson, LessonStatus
from web.models.package import (
    CreditTransaction,
    CreditTransactionType,
    StudentPackage,
    StudentPackageStatus,
    TransactionSource,
)


# --------------------------------------------------
# Exceptions
# --------------------------------------------------

class CreditError(Exception):
    """Base exception for credit-related operations."""


class InsufficientCreditsError(CreditError):
    """The package has no available credits."""


class StudentPackageNotFoundError(CreditError):
    """The requested student package does not exist."""


class PackageNotAvailableError(CreditError):
    """The package is not currently available for use."""


class CreditConflictError(CreditError):
    """The credit balance changed unexpectedly."""


class IdempotencyKeyReuseError(CreditError):
    """An idempotency key was reused for a different operation."""


# --------------------------------------------------
# Validation
# --------------------------------------------------

def validate_credit_transaction(
        student_package: StudentPackage,
        lesson: Lesson,
) -> None:
    """Validate that the package can pay for this lesson."""

    if student_package.student_id != lesson.student_id:
        raise ValueError(
            "The package and lesson must belong to the same student."
        )

    # Use the purchased package's snapshot, not the current
    # catalogue package's lesson_type_id.
    if student_package.lesson_type_id != lesson.lesson_type_id:
        raise ValueError(
            "The package is not valid for this lesson type."
        )


def _validate_actor(
        source: TransactionSource,
        created_by_id: int | None,
) -> None:
    """Validate the transaction actor against the model constraints."""

    if source in {
        TransactionSource.ADMIN,
        TransactionSource.STUDENT,
    } and created_by_id is None:
        raise ValueError(
            "Admin and student transactions require an actor."
        )

    if source in {
        TransactionSource.SYSTEM,
        TransactionSource.PAYMENT_PROVIDER,
    } and created_by_id is not None:
        raise ValueError(
            "System and payment-provider transactions "
            "must not specify an actor."
        )


def _load_student_package(
        student_package: StudentPackage,
) -> StudentPackage:
    """Retrieve a fresh version of the package from the database."""

    if student_package.id is None:
        raise StudentPackageNotFoundError(
            "The student package has not been persisted."
        )

    package = db.session.scalar(
        select(StudentPackage)
        .where(StudentPackage.id == student_package.id)
        .execution_options(populate_existing=True)
    )

    if package is None:
        raise StudentPackageNotFoundError(
            "The student package could not be found."
        )

    return package


def _find_existing_transaction(
        *,
        idempotency_key: str,
        student_package_id: int,
        lesson_id: int,
        amount: int,
        transaction_type: CreditTransactionType,
        source: TransactionSource,
        created_by_id: int | None,
) -> CreditTransaction | None:
    """Return an existing identical operation or reject key reuse."""

    existing = db.session.scalar(
        select(CreditTransaction).where(
            CreditTransaction.idempotency_key == idempotency_key,
        )
    )

    if existing is None:
        return None

    same_operation = (
            existing.student_package_id == student_package_id
            and existing.lesson_id == lesson_id
            and existing.amount == amount
            and existing.transaction_type == transaction_type
            and existing.source == source
            and existing.created_by_id == created_by_id
    )

    if not same_operation:
        raise IdempotencyKeyReuseError(
            "The idempotency key belongs to a different transaction."
        )

    return existing


# --------------------------------------------------
# Credit deduction
# --------------------------------------------------

def deduct_credit(
        student_package: StudentPackage,
        lesson: Lesson,
        *,
        idempotency_key: str,
        source: TransactionSource = TransactionSource.SYSTEM,
        created_by_id: int | None = None,
) -> CreditTransaction:
    """
    Deduct one credit for a confirmed lesson booking.

    This function:
        1. Retrieves the latest package state.
        2. Validates package ownership and lesson type.
        3. Checks for an existing transaction.
        4. Atomically deducts one credit.
        5. Updates the package status if exhausted.
        6. Records the credit transaction.

    IMPORTANT:
        This function does not commit the database session.
        The calling operation owns the transaction boundary.
    """

    if not idempotency_key or len(idempotency_key) > 100:
        raise ValueError(
            "A valid idempotency key of at most 100 characters is required."
        )

    _validate_actor(source, created_by_id)

    package: StudentPackage = _load_student_package(student_package)

    validate_credit_transaction(package, lesson)

    if source == TransactionSource.STUDENT:
        if created_by_id != lesson.student_id:
            raise ValueError(
                "A student can only initiate their own transactions."
            )

    if lesson.id is None:
        raise ValueError(
            "The lesson must be saved before deducting credits."
        )

    if bool(lesson.status != LessonStatus.BOOKED):
        raise ValueError(
            "Credits can only be deducted for booked lessons."
        )

    # An identical retry must not deduct another credit.
    existing = _find_existing_transaction(
        idempotency_key=idempotency_key,
        student_package_id=package.id,
        lesson_id=lesson.id,
        amount=-1,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        source=source,
        created_by_id=created_by_id,
    )

    if existing is not None:
        return existing

    if bool(package.status == StudentPackageStatus.EXHAUSTED):
        raise InsufficientCreditsError(
            "This package has no remaining credits."
        )

    if bool(package.status != StudentPackageStatus.ACTIVE):
        raise PackageNotAvailableError(
            "This package is not currently active."
        )

    if package.credits_remaining < 1:
        raise InsufficientCreditsError(
            "This package has no remaining credits."
        )

    # The WHERE clause makes the deduction atomic.
    # Only one concurrent transaction can successfully
    # consume the final available credit.
    result = db.session.execute(
        update(StudentPackage)
        .where(
            StudentPackage.id == package.id,
            StudentPackage.student_id == lesson.student_id,
            StudentPackage.lesson_type_id == lesson.lesson_type_id,
            StudentPackage.status == StudentPackageStatus.ACTIVE,
            StudentPackage.credits_remaining >= 1,
        )
        .values(
            credits_remaining=(
                    StudentPackage.credits_remaining - 1
            ),
            status=case(
                (
                    StudentPackage.credits_remaining == 1,
                    StudentPackageStatus.EXHAUSTED,
                ),
                else_=StudentPackageStatus.ACTIVE,
            ),
        ),
        execution_options={
            "synchronize_session": "fetch",
        },
    )

    if result.rowcount != 1:
        # Determine why the conditional update failed.
        current = db.session.execute(
            select(
                StudentPackage.status,
                StudentPackage.credits_remaining,
            ).where(
                StudentPackage.id == package.id,
            )
        ).one_or_none()

        if current is None:
            raise StudentPackageNotFoundError(
                "The student package no longer exists."
            )

        if (
                current.status == StudentPackageStatus.EXHAUSTED
                or (
                current.status == StudentPackageStatus.ACTIVE
                and current.credits_remaining < 1
        )
        ):
            raise InsufficientCreditsError(
                "The package has no remaining credits."
            )

        if current.status != StudentPackageStatus.ACTIVE:
            raise PackageNotAvailableError(
                "The package is no longer active."
            )

        raise CreditConflictError(
            "The credit balance changed during this operation."
        )

    # Record the debit in the ledger.
    transaction = CreditTransaction(
        student_package_id=package.id,
        lesson_id=lesson.id,
        created_by_id=created_by_id,
        idempotency_key=idempotency_key,
        amount=-1,
        source=source,
        transaction_type=CreditTransactionType.BOOK_LESSON,
        description=f"Credit used for lesson #{lesson.id}",
    )

    db.session.add(transaction)

    # Ensure database constraints are checked before returning.
    db.session.flush()

    return transaction
