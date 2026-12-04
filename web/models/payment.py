from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.package import CreditTransaction, StudentPackage
    from web.models.user import User


class PaymentProvider(StrEnum):
    PAYPAL = "paypal"
    PAYSTACK = "paystack"
    PAYFAST = "payfast"
    BANK_TRANSFER = "bank_transfer"
    OTHER = "other"


class PaymentMethod(StrEnum):
    INVOICE = "invoice"
    HOSTED_CHECKOUT = "hosted_checkout"
    MANUAL = "manual"
    BANK_TRANSFER = "bank_transfer"


class PaymentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PARTIALLY_REFUNDED = "partially_refunded"
    REFUNDED = "refunded"


class Payment(db.Model):
    __tablename__ = "payments"

    __table_args__ = (
        CheckConstraint(
            """amount > 0""",
            name="ck_payments_positive_amount",
        ),
        CheckConstraint(
            "length(trim(currency)) = 3",
            name="ck_payments_currency_length",
        ),
        CheckConstraint(
            "length(trim(provider_reference)) > 0 OR provider_reference IS NULL",
            name="ck_payments_failure_provider_reference",
        ),
        CheckConstraint(
            "length(trim(failure_reason)) > 0 OR failure_reason IS NULL",
            name="ck_payments_failure_reason",
        ),
        CheckConstraint(
            "refunded_amount >= 0 AND refunded_amount <= amount",
            name="ck_payments_refunded_amount_range",
        ),
        CheckConstraint(
            f"""
            (
                status = '{PaymentStatus.REFUNDED.value}'
                AND refunded_amount = amount
            )
            OR
            (
                status = '{PaymentStatus.PARTIALLY_REFUNDED.value}'
                AND refunded_amount > 0
                AND refunded_amount < amount
            )
            OR
            (
                status NOT IN (
                    '{PaymentStatus.REFUNDED.value}',
                    '{PaymentStatus.PARTIALLY_REFUNDED.value}'
                )
                AND refunded_amount = 0
            )
            """,
            name="ck_payments_refund_status",
        ),
        CheckConstraint(
            f"""
            (
                status IN (
                    '{PaymentStatus.SUCCEEDED.value}',
                    '{PaymentStatus.PARTIALLY_REFUNDED.value}',
                    '{PaymentStatus.REFUNDED.value}'
                )
                AND paid_at IS NOT NULL
            )
            OR
            (
                status IN (
                    '{PaymentStatus.PENDING.value}',
                    '{PaymentStatus.PROCESSING.value}',
                    '{PaymentStatus.FAILED.value}',
                    '{PaymentStatus.CANCELLED.value}'
                )
                AND paid_at IS NULL
            )
            """,
            name="ck_payments_paid_at_status",
        ),
        CheckConstraint(
            "length(currency) = 3 AND currency = upper(currency)",
            name="ck_payments_currency_format",
        ),

        UniqueConstraint(
            "provider",
            "provider_reference",
            name="uq_payments_provider_reference",
        ),
    )

    id: Mapped[int] = mapped_column(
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

    provider: Mapped[PaymentProvider] = mapped_column(
        nullable=False,
    )

    method: Mapped[PaymentMethod] = mapped_column(
        nullable=False,
    )

    status: Mapped[PaymentStatus] = mapped_column(
        nullable=False,
        default=PaymentStatus.PENDING,
        server_default=PaymentStatus.PENDING.value,
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    refunded_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    provider_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    checkout_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        unique=True,
    )

    failure_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
        onupdate=func.now(),
    )

    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    student_package: Mapped["StudentPackage"] = relationship(
        back_populates="payments",
    )

    created_by: Mapped["User | None"] = relationship(
        foreign_keys=[created_by_id],
        back_populates="created_payments",
    )

    # One payment to many credit transactions
    credit_transactions: Mapped[list["CreditTransaction"]] = relationship(
        foreign_keys="CreditTransaction.payment_id",
        back_populates="payment",
        order_by="CreditTransaction.id",
    )


class PaymentWebhookEvent(db.Model):
    __tablename__ = "payment_webhook_events"

    __table_args__ = (
        CheckConstraint(
            "length(trim(provider_event_id)) > 0",
            name="ck_payment_webhook_events_provider_event_id",
        ),
        CheckConstraint(
            "length(trim(event_type)) > 0 OR event_type",
            name="ck_payment_webhook_events_event_type",
        ),
        CheckConstraint(
            "length(trim(processing_error)) > 0 OR processing_error IS NULL",
            name="ck_payment_webhook_events_processing_error",
        ),

        UniqueConstraint(
            "provider",
            "provider_event_id",
            name="uq_payment_webhook_provider_event",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    provider: Mapped[PaymentProvider] = mapped_column(
        nullable=False,
    )

    provider_event_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    payload: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    processing_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
