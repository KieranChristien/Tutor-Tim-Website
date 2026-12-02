from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.lesson import LessonType, Lesson
    from web.models.payment import Payment
    from web.models.user import User


class StudentPackageStatus(StrEnum):
    ACTIVE = "active"
    EXHAUSTED = "exhausted"
    PENDING_PAYMENT = "pending_payment"
    REFUNDED = "refunded"


class CreditTransactionType(StrEnum):
    PURCHASE_PACKAGE = "purchase_package"
    BOOK_LESSON = "book_lesson"
    REFUND_PACKAGE = "refund_package"
    REFUND_LESSON = "refund_lesson"
    MANUAL = "manual"


class TransactionSource(StrEnum):
    STUDENT = "student"
    ADMIN = "admin"
    SYSTEM = "system"
    PAYMENT_PROVIDER = "payment_provider"


class Package(db.Model):
    __tablename__ = "packages"

    __table_args__ = (
        CheckConstraint(
            """lesson_count > 0""",
            name="ck_packages_lesson_count",
        ),
        CheckConstraint(
            """price >= 0""",
            name="ck_packages_price",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    lesson_type_id: Mapped[int] = mapped_column(
        ForeignKey("lesson_types.id"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    lesson_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    lesson_type: Mapped["LessonType"] = relationship(
        back_populates="packages",
    )

    student_packages: Mapped[list["StudentPackage"]] = relationship(
        back_populates="package",
        order_by="StudentPackage.id",
    )


class StudentPackage(db.Model):
    __tablename__ = "student_packages"

    __table_args__ = (
        CheckConstraint(
            """credits_granted > 0""",
            name="ck_student_packages_credits_granted",
        ),
        CheckConstraint(
            """price_paid >= 0""",
            name="ck_student_packages_price_paid",
        ),
        CheckConstraint(
            "credits_remaining >= 0",
            name="ck_student_packages_nonnegative_credits",
        ),
        CheckConstraint(
            "credits_remaining <= credits_granted",
            name="ck_student_packages_credits_within_limit",
        ),
        CheckConstraint(
            f"""
            (
                status = '{StudentPackageStatus.ACTIVE.value}'
                AND credits_remaining > 0
            )
            OR
            (
                status = '{StudentPackageStatus.EXHAUSTED.value}'
                AND credits_remaining = 0
            )
            OR
            (
                status IN ('{StudentPackageStatus.PENDING_PAYMENT.value}', '{StudentPackageStatus.REFUNDED.value}')
                AND credits_remaining = 0
            )
            """,
            name="ck_student_packages_status_balance",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    package_id: Mapped[int] = mapped_column(
        ForeignKey("packages.id"),
        nullable=False,
        index=True,
    )

    lesson_type_id: Mapped[int] = mapped_column(
        ForeignKey("lesson_types.id"),
        nullable=False,
        index=True,
    )

    credits_granted: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    credits_remaining: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    price_paid: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    status: Mapped[StudentPackageStatus] = mapped_column(
        nullable=False,
    )

    purchased_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    # Many transactions to one student package
    credit_transactions: Mapped[list["CreditTransaction"]] = relationship(
        back_populates="student_package",
        order_by="CreditTransaction.id",
    )

    # One student to many student packages
    student: Mapped["User"] = relationship(
        back_populates="student_packages",
    )

    # One package to many student_packages
    package: Mapped["Package"] = relationship(
        back_populates="student_packages",
    )

    # One lesson_type to many student_packages
    lesson_type: Mapped["LessonType"] = relationship(
        back_populates="student_packages",
    )

    payments: Mapped[list["Payment"]] = relationship(
        back_populates="student_package",
        order_by="Payment.id",
    )


class CreditTransaction(db.Model):
    __tablename__ = "credit_transactions"

    __table_args__ = (
        CheckConstraint(
            """amount <> 0""",
            name="ck_credit_transactions_nonzero_amount",
        ),
        CheckConstraint(
            f"""
            (transaction_type = '{CreditTransactionType.PURCHASE_PACKAGE.value}' AND amount > 0)
            OR
            (transaction_type = '{CreditTransactionType.BOOK_LESSON.value}' AND amount < 0)
            OR
            (transaction_type = '{CreditTransactionType.REFUND_PACKAGE.value}' AND amount < 0)
            OR
            (transaction_type = '{CreditTransactionType.REFUND_LESSON.value}' AND amount > 0)
            OR
            (transaction_type = '{CreditTransactionType.MANUAL.value}')
            """,
            name="ck_credit_transactions_type",
        ),
        CheckConstraint(
            f"""
        (
            transaction_type IN (
                '{CreditTransactionType.BOOK_LESSON.value}',
                '{CreditTransactionType.REFUND_LESSON.value}'
            )
            AND lesson_id IS NOT NULL
        )
        OR
        (
            transaction_type IN (
                '{CreditTransactionType.PURCHASE_PACKAGE.value}',
                '{CreditTransactionType.REFUND_PACKAGE.value}'
            )
            AND lesson_id IS NULL
        )
        OR transaction_type = '{CreditTransactionType.MANUAL.value}'
        """,
            name="ck_credit_transactions_lesson_reference",
        ),
        CheckConstraint(
            f"""
            (
                source IN (
                    '{TransactionSource.ADMIN.value}',
                    '{TransactionSource.STUDENT.value}'
                )
                AND created_by_id IS NOT NULL
            )
            OR
            (
                source IN (
                    '{TransactionSource.SYSTEM.value}',
                    '{TransactionSource.PAYMENT_PROVIDER.value}'
                )
                AND created_by_id IS NULL
            )
            """,
            name="ck_credit_transactions_created_by_reference",
        ),

        UniqueConstraint(
            "lesson_id",
            "transaction_type",
            name="uq_credit_transactions_lesson_type",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    student_package_id: Mapped[int] = mapped_column(
        ForeignKey("student_packages.id"),
        nullable=False,
        index=True,
    )

    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    lesson_id: Mapped[int | None] = mapped_column(
        ForeignKey("lessons.id"),
        nullable=True,
        index=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        unique=True,
    )

    amount: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    source: Mapped[TransactionSource] = mapped_column(
        nullable=False,
    )

    transaction_type: Mapped[CreditTransactionType] = mapped_column(
        nullable=False,
    )

    description: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    # One student package to many transactions
    student_package: Mapped["StudentPackage"] = relationship(
        back_populates="credit_transactions",
    )

    # One user to many transactions
    created_by: Mapped["User | None"] = relationship(
        back_populates="created_transactions",
    )

    # One lesson to many transactions
    lesson: Mapped["Lesson | None"] = relationship(
        back_populates="credit_transactions",
    )

Index(
    "uq_credit_transactions_one_package_purchase",
    CreditTransaction.student_package_id,
    unique=True,
    postgresql_where=(
            CreditTransaction.transaction_type
            == CreditTransactionType.PURCHASE_PACKAGE
    ),
    sqlite_where=(
            CreditTransaction.transaction_type
            == CreditTransactionType.PURCHASE_PACKAGE
    ),
)

Index(
    "uq_credit_transactions_one_package_refund",
    CreditTransaction.student_package_id,
    unique=True,
    postgresql_where=(
        CreditTransaction.transaction_type
        == CreditTransactionType.REFUND_PACKAGE
    ),
    sqlite_where=(
        CreditTransaction.transaction_type
        == CreditTransactionType.REFUND_PACKAGE
    ),
)
