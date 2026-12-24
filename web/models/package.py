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
    text,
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
    PENDING_ACTIVATION = "pending_activation"
    UNSUCCESSFUL_PAYMENT = "unsuccessful_payment"

    PENDING_REFUND = "pending_refund"
    REFUNDED = "refunded"


class CreditTransactionType(StrEnum):
    PURCHASE_PACKAGE = "purchase_package"
    GRANT_FREE_PACKAGE = "grant_free_package"

    BOOK_LESSON = "book_lesson"
    REFUND_PACKAGE = "refund_package"
    REFUND_LESSON = "refund_lesson"

    MANUAL = "manual"


class CreditTransactionSource(StrEnum):
    STUDENT = "student"
    ADMIN = "admin"
    SYSTEM = "system"
    PAYMENT_PROVIDER = "payment_provider"


class Package(db.Model):
    __tablename__ = "packages"

    __table_args__ = (
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_packages_name_not_empty",
        ),
        CheckConstraint(
            "length(trim(description)) > 0 OR description IS NULL",
            name="ck_packages_description",
        ),
        CheckConstraint(
            """
            (
            length(trim(display_label)) > 0
            AND display_label = upper(display_label)
            ) OR display_label IS NULL
            """,
            name="ck_packages_display_label",
        ),
        CheckConstraint(
            "length(trim(ideal_for)) > 0 OR ideal_for IS NULL",
            name="ck_packages_ideal_for",
        ),
        CheckConstraint(
            "length(trim(recommended_pace)) > 0 OR recommended_pace IS NULL",
            name="ck_packages_recommended_pace",
        ),
        CheckConstraint(
            """
            length(trim(currency)) = 3
            AND length(currency) = 3
            AND currency = upper(currency)
            """,
            name="ck_packages_currency_format",
        ),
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
        ForeignKey("lesson_types.id", ondelete="RESTRICT"),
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

    display_label: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    ideal_for: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    recommended_pace: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    lesson_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    is_one_time: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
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
            "length(trim(package_name)) > 0",
            name="ck_student_packages_package_name_not_empty",
        ),
        CheckConstraint(
            """credits_granted > 0""",
            name="ck_student_packages_credits_granted",
        ),
        CheckConstraint(
            """
            length(trim(currency)) = 3
            AND length(currency) = 3
            AND currency = upper(currency)
            """,
            name="ck_student_packages_currency_format",
        ),
        CheckConstraint(
            """
            acquisition_idempotency_key IS NULL
            OR length(trim(acquisition_idempotency_key)) > 0
            """,
            name="ck_student_packages_acquisition_idempotency_key",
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
                status = '{StudentPackageStatus.PENDING_REFUND.value}'
            )
            OR
            (
                status IN (
                    '{StudentPackageStatus.PENDING_PAYMENT.value}',
                    '{StudentPackageStatus.PENDING_ACTIVATION.value}',
                    '{StudentPackageStatus.REFUNDED.value}',
                    '{StudentPackageStatus.UNSUCCESSFUL_PAYMENT.value}'
                )
                AND credits_remaining = 0
            )
            """,
            name="ck_student_packages_status_balance",
        ),

        Index(
            "uq_student_packages_one_time_claim",
            "student_id",
            "package_id",
            unique=True,
            postgresql_where=text(
                f"""
            is_one_time IS TRUE
            AND status NOT IN (
            '{StudentPackageStatus.REFUNDED.value}',
            '{StudentPackageStatus.UNSUCCESSFUL_PAYMENT.value}'
            )
            """,
            ),
            sqlite_where=text(
                f"""
            is_one_time IS TRUE
            AND status NOT IN (
            '{StudentPackageStatus.REFUNDED.value}',
            '{StudentPackageStatus.UNSUCCESSFUL_PAYMENT.value}'
            )
            """,
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    package_id: Mapped[int] = mapped_column(
        ForeignKey("packages.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    lesson_type_id: Mapped[int] = mapped_column(
        ForeignKey("lesson_types.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    package_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    price_paid: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    credits_granted: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    credits_remaining: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    status: Mapped[StudentPackageStatus] = mapped_column(
        nullable=False,
    )

    acquisition_idempotency_key: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
        unique=True,
    )

    is_one_time: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )

    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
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

    # Many transactions to one student package
    credit_transactions: Mapped[list["CreditTransaction"]] = relationship(
        back_populates="student_package",
        order_by="CreditTransaction.created_at",
    )

    # Many payments to one student package
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="student_package",
        order_by="Payment.created_at",
    )


class CreditTransaction(db.Model):
    __tablename__ = "credit_transactions"

    __table_args__ = (
        CheckConstraint(
            """amount <> 0""",
            name="ck_credit_transactions_nonzero_amount",
        ),

        CheckConstraint(
            "length(trim(description)) > 0",
            name="ck_credit_transactions_description",
        ),

        CheckConstraint(
            """
            length(trim(idempotency_key)) > 0
            """,
            name="ck_credit_transactions_idempotency_key",
        ),

        # Enforce the permitted credit direction for each operation.
        CheckConstraint(
            f"""
            (
                transaction_type = '{CreditTransactionType.PURCHASE_PACKAGE.value}' 
                AND amount > 0
            )
            OR
            (
                transaction_type = '{CreditTransactionType.GRANT_FREE_PACKAGE.value}'
                AND amount > 0
            )
            OR
            (
                transaction_type = '{CreditTransactionType.BOOK_LESSON.value}' 
                AND amount = -1
            )
            OR
            (
                transaction_type = '{CreditTransactionType.REFUND_PACKAGE.value}' 
                AND amount < 0
            )
            OR
            (
                transaction_type = '{CreditTransactionType.REFUND_LESSON.value}' 
                AND amount = 1
            )
            OR
            transaction_type = '{CreditTransactionType.MANUAL.value}'
            """,
            name="ck_credit_transactions_type",
        ),

        # Enforce which references each transaction type requires.
        CheckConstraint(
            f"""
        (
            transaction_type IN (
                '{CreditTransactionType.BOOK_LESSON.value}',
                '{CreditTransactionType.REFUND_LESSON.value}'
            )
            AND lesson_id IS NOT NULL
            AND payment_id IS NULL
            AND source IN (
                '{CreditTransactionSource.STUDENT.value}',
                '{CreditTransactionSource.ADMIN.value}',
                '{CreditTransactionSource.SYSTEM.value}'
            )
        )
        OR
        (
            transaction_type IN (
                '{CreditTransactionType.PURCHASE_PACKAGE.value}',
                '{CreditTransactionType.REFUND_PACKAGE.value}'
            )
            AND lesson_id IS NULL
            AND payment_id IS NOT NULL
            AND source = '{CreditTransactionSource.PAYMENT_PROVIDER.value}'
        )
        OR
        (
            transaction_type = '{CreditTransactionType.GRANT_FREE_PACKAGE.value}'
            AND lesson_id IS NULL
            AND payment_id IS NULL
            AND source IN (
                '{CreditTransactionSource.STUDENT.value}',
                '{CreditTransactionSource.ADMIN.value}',
                '{CreditTransactionSource.SYSTEM.value}'
            )
        )
        OR 
        (
            transaction_type = '{CreditTransactionType.MANUAL.value}'
            AND lesson_id IS NULL
            AND payment_id IS NULL
            AND source = '{CreditTransactionSource.ADMIN.value}'
        )
        """,
            name="ck_credit_transactions_references",
        ),

        # Validate who is allowed to create the transaction.
        CheckConstraint(
            f"""
            (
                source IN (
                    '{CreditTransactionSource.ADMIN.value}',
                    '{CreditTransactionSource.STUDENT.value}'
                )
                AND created_by_id IS NOT NULL
            )
            OR
            (
                source IN (
                    '{CreditTransactionSource.SYSTEM.value}',
                    '{CreditTransactionSource.PAYMENT_PROVIDER.value}'
                )
                AND created_by_id IS NULL
            )
            """,
            name="ck_credit_transactions_created_by_reference",
        ),

        # One booking and one refund at most per lesson.
        UniqueConstraint(
            "lesson_id",
            "transaction_type",
            name="uq_credit_transactions_lesson_type",
        ),

        # One purchase/refund operation of each type per payment.
        UniqueConstraint(
            "payment_id",
            "transaction_type",
            name="uq_credit_transactions_payment_type",
        ),

        # One initial package purchase.
        Index(
            "uq_credit_transactions_one_package_acquisition",
            "student_package_id",
            unique=True,
            postgresql_where=text(
                """
                transaction_type IN (
                    'purchase_package',
                    'grant_free_package'
                )
                """,
            ),
            sqlite_where=text(
                """
                transaction_type IN (
                    'purchase_package',
                    'grant_free_package'
                )
                """,
            ),
        ),

        # One package refund.
        Index(
            "uq_credit_transactions_one_package_refund",
            "student_package_id",
            unique=True,
            postgresql_where=text(
                f"transaction_type = '{CreditTransactionType.REFUND_PACKAGE.value}'",
            ),
            sqlite_where=text(
                f"transaction_type = '{CreditTransactionType.REFUND_PACKAGE.value}'",
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    student_package_id: Mapped[int] = mapped_column(
        ForeignKey("student_packages.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    lesson_id: Mapped[int | None] = mapped_column(
        ForeignKey("lessons.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"),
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

    source: Mapped[CreditTransactionSource] = mapped_column(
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

    # Many credit transactions to one payment
    payment: Mapped["Payment | None"] = relationship(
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
