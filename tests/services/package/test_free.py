from decimal import Decimal

import pytest
from sqlalchemy import func, select

from web import db
from web.constants.currencies import BASE_CURRENCY
from web.models.package import (
    CreditTransaction,
    CreditTransactionType,
    StudentPackage,
    StudentPackageStatus,
)
from web.models.outbox import OutboxEvent
from web.models.user import UserRole
from web.services.package.free import (
    FreePackageConflictError,
    FreePackageError,
    _free_package_grant_idempotency_key,
    claim_free_package,
)


def test_free_claim_grants_credits_and_creates_outbox_event(
    user_factory, package_factory,
):
    student = user_factory()
    package = package_factory(price=Decimal("0.00"), lesson_count=4)

    claimed = claim_free_package(
        student_id=student.id,
        package_id=package.id,
        idempotency_key="free-claim-1",
    )

    assert claimed.status == StudentPackageStatus.ACTIVE
    assert claimed.credits_granted == 4
    assert claimed.credits_remaining == 4
    transaction = db.session.scalar(
        select(CreditTransaction).where(
            CreditTransaction.student_package_id == claimed.id,
        ),
    )
    assert transaction.transaction_type == CreditTransactionType.GRANT_FREE_PACKAGE
    assert transaction.amount == 4
    assert transaction.idempotency_key == _free_package_grant_idempotency_key(
        "free-claim-1",
    )
    event = db.session.scalar(select(OutboxEvent))
    assert event.event_type == "student_package.free_claimed"
    assert db.session.scalar(select(func.count()).select_from(StudentPackage)) == 1


def test_identical_free_claim_is_idempotent(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=Decimal("0.00"))
    first = claim_free_package(
        student_id=student.id, package_id=package.id, idempotency_key="claim-again",
    )
    second = claim_free_package(
        student_id=student.id, package_id=package.id, idempotency_key="claim-again",
    )
    assert first.id == second.id
    assert db.session.scalar(select(func.count()).select_from(StudentPackage)) == 1
    assert db.session.scalar(select(func.count()).select_from(CreditTransaction)) == 1
    assert db.session.scalar(select(func.count()).select_from(OutboxEvent)) == 1


def test_120_character_claim_key_is_supported(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=Decimal("0.00"))
    key = "k" * 120
    claimed = claim_free_package(
        student_id=student.id, package_id=package.id, idempotency_key=key,
    )
    transaction = db.session.scalar(
        select(CreditTransaction).where(
            CreditTransaction.student_package_id == claimed.id,
        ),
    )
    assert len(claimed.acquisition_idempotency_key) == 120
    assert len(transaction.idempotency_key) == 83
    assert transaction.idempotency_key == _free_package_grant_idempotency_key(key)


def test_reused_claim_key_for_another_package_conflicts(user_factory, package_factory):
    student = user_factory()
    first_package = package_factory(price=Decimal("0.00"))
    second_package = package_factory(price=Decimal("0.00"))
    claim_free_package(
        student_id=student.id, package_id=first_package.id, idempotency_key="reused",
    )
    with pytest.raises(FreePackageConflictError):
        claim_free_package(
            student_id=student.id,
            package_id=second_package.id,
            idempotency_key="reused",
        )


def test_reused_claim_key_for_another_student_conflicts(user_factory, package_factory):
    student_one = user_factory()
    student_two = user_factory()
    package = package_factory(price=Decimal("0.00"))
    claim_free_package(
        student_id=student_one.id, package_id=package.id, idempotency_key="reused",
    )
    with pytest.raises(FreePackageConflictError):
        claim_free_package(
            student_id=student_two.id, package_id=package.id, idempotency_key="reused",
        )


def test_free_claim_rejects_paid_package(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=Decimal("1.00"))
    with pytest.raises(FreePackageError, match="zero-priced"):
        claim_free_package(
            student_id=student.id, package_id=package.id, idempotency_key="paid",
        )


def test_free_claim_rejects_inactive_package(user_factory, package_factory):
    student = user_factory()
    package = package_factory(price=Decimal("0.00"), is_active=False)
    with pytest.raises(FreePackageError):
        claim_free_package(
            student_id=student.id, package_id=package.id, idempotency_key="inactive",
        )


def test_free_claim_rejects_admin(user_factory, package_factory):
    admin = user_factory(role=UserRole.ADMIN)
    package = package_factory(price=Decimal("0.00"))
    with pytest.raises(FreePackageError, match="Only a student"):
        claim_free_package(
            student_id=admin.id, package_id=package.id, idempotency_key="admin",
        )


def test_free_claim_rejects_inactive_student(user_factory, package_factory):
    student = user_factory(is_active=False)
    package = package_factory(price=Decimal("0.00"))
    with pytest.raises(FreePackageError, match="inactive"):
        claim_free_package(
            student_id=student.id,
            package_id=package.id,
            idempotency_key="inactive-user",
        )


@pytest.mark.parametrize("key", ["", "   ", "x" * 121, None])
def test_free_claim_rejects_invalid_idempotency_key(user_factory, package_factory, key):
    student = user_factory()
    package = package_factory(price=Decimal("0.00"))
    with pytest.raises(ValueError):
        claim_free_package(
            student_id=student.id,
            package_id=package.id,
            idempotency_key=key,
        )


def test_grant_key_is_deterministic_and_namespaced():
    first = _free_package_grant_idempotency_key("claim-abc")
    second = _free_package_grant_idempotency_key("claim-abc")
    assert first == second
    assert first.startswith("free-package-grant:")
    assert len(first) == 83
    assert first != _free_package_grant_idempotency_key("claim-def")


def test_free_package_claim_rejects_inactive_lesson_type(
    user_factory,
    lesson_type_factory,
    package_factory,
):
    from web.services.package.free import (
        FreePackageUnavailableError,
        claim_free_package,
    )

    student = user_factory()

    lesson_type = lesson_type_factory(
        is_active=False,
    )

    package = package_factory(
        lesson_type=lesson_type,
        is_active=True,
        price=Decimal("0.00"),
    )

    with pytest.raises(FreePackageUnavailableError):
        claim_free_package(
            student_id=student.id,
            package_id=package.id,
            idempotency_key="inactive-free-package",
        )

    assert db.session.scalar(
        select(func.count()).select_from(StudentPackage),
    ) == 0


def test_free_claim_rejects_inactive_lesson_type(
    user_factory,
    package_factory,
    lesson_type_factory,
):
    student = user_factory()
    inactive_type = lesson_type_factory(is_active=False)
    package = package_factory(
        lesson_type=inactive_type,
        price=Decimal("0.00"),
    )

    with pytest.raises(FreePackageError, match="lesson type"):
        claim_free_package(
            student_id=student.id,
            package_id=package.id,
            idempotency_key="inactive-lesson-type",
        )


def test_free_claim_rejects_missing_package(user_factory):
    student = user_factory()

    with pytest.raises(FreePackageError, match="does not exist"):
        claim_free_package(
            student_id=student.id,
            package_id=999999,
            idempotency_key="missing-package",
        )


def test_free_claim_preserves_existing_package_snapshot_after_catalogue_change(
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
        lesson_count=4,
        price=Decimal("0.00"),
        currency=BASE_CURRENCY,
    )

    original_claim = claim_free_package(
        student_id=first_student.id,
        package_id=package.id,
        idempotency_key="original-free-claim",
    )

    # Simulate an administrator changing the catalogue package.
    package.lesson_type_id = replacement_type.id
    package.lesson_count = 8
    package.currency = BASE_CURRENCY
    db.session.flush()

    new_claim = claim_free_package(
        student_id=second_student.id,
        package_id=package.id,
        idempotency_key="new-free-claim",
    )

    db.session.refresh(original_claim)

    # The original acquisition retains its original snapshot.
    assert original_claim.lesson_type_id == original_type.id
    assert original_claim.credits_granted == 4
    assert original_claim.price_paid == Decimal("0.00")
    assert original_claim.currency == BASE_CURRENCY

    # A subsequent acquisition uses the current package configuration.
    assert new_claim.lesson_type_id == replacement_type.id
    assert new_claim.credits_granted == 8
    assert new_claim.price_paid == Decimal("0.00")
    assert new_claim.currency == BASE_CURRENCY
