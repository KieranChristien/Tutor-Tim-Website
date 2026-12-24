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
    func, text, Index,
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


class PaymentRefundStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PaymentWebhookStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    IGNORED = "ignored"
    DEAD_LETTER = "dead_letter"


class Payment(db.Model):
    __tablename__ = "payments"

    __table_args__ = (
        CheckConstraint(
            """amount > 0""",
            name="ck_payments_positive_amount",
        ),
        CheckConstraint(
            """
            length(trim(currency)) = 3
            AND length(currency) = 3
            AND currency = upper(currency)
            """,
            name="ck_payments_currency_format",
        ),
        CheckConstraint(
            "provider_order_reference IS NULL "
            "OR length(trim(provider_order_reference)) > 0",
            name="ck_payments_provider_order_reference_not_empty",
        ),
        CheckConstraint(
            "provider_reference IS NULL "
            "OR length(trim(provider_reference)) > 0",
            name="ck_payments_provider_reference_not_empty",
        ),
        CheckConstraint(
            "checkout_url IS NULL "
            "OR length(trim(checkout_url)) > 0",
            name="ck_payments_checkout_url_not_empty",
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
            "length(trim(idempotency_key)) > 0",
            name="ck_payments_idempotency_key_not_empty",
        ),

        UniqueConstraint(
            "provider",
            "provider_order_reference",
            name="uq_payments_provider_order_reference",
        ),
        UniqueConstraint(
            "provider",
            "provider_reference",
            name="uq_payments_provider_reference",
        ),
        CheckConstraint(
            "updated_at >= created_at",
            name="ck_payments_updated_at_chronology",
        ),
        CheckConstraint(
            "paid_at IS NULL OR paid_at >= created_at",
            name="ck_payments_paid_at_chronology",
        ),

        Index(
            "uq_payments_one_non_retryable_payment_per_package",
            "student_package_id",
            unique=True,
            postgresql_where=text(
                f"""
                status IN (
                    '{PaymentStatus.PENDING.value}',
                    '{PaymentStatus.PROCESSING.value}',
                    '{PaymentStatus.SUCCEEDED.value}',
                    '{PaymentStatus.PARTIALLY_REFUNDED.value}',
                    '{PaymentStatus.REFUNDED.value}'
                )
                """,
            ),
            sqlite_where=text(
                f"""
                status IN (
                    '{PaymentStatus.PENDING.value}',
                    '{PaymentStatus.PROCESSING.value}',
                    '{PaymentStatus.SUCCEEDED.value}',
                    '{PaymentStatus.PARTIALLY_REFUNDED.value}',
                    '{PaymentStatus.REFUNDED.value}'
                )
                """,
            ),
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

    provider_order_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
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

    refunds: Mapped[list["PaymentRefund"]] = relationship(
        back_populates="payment",
        order_by="PaymentRefund.id",
    )

    webhook_events: Mapped[list["PaymentWebhookEvent"]] = relationship(
        back_populates="payment",
        order_by="PaymentWebhookEvent.received_at",
    )

    # One payment to many credit transactions
    credit_transactions: Mapped[list["CreditTransaction"]] = relationship(
        foreign_keys="CreditTransaction.payment_id",
        back_populates="payment",
        order_by="CreditTransaction.id",
    )


class PaymentRefund(db.Model):
    """A single refund operation against a payment."""

    __tablename__ = "payment_refunds"

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_payment_refunds_positive_amount",
        ),
        CheckConstraint(
            """
            length(currency) = 3
            AND currency = upper(currency)
            AND length(trim(currency)) = 3
            """,
            name="ck_payment_refunds_currency_format",
        ),
        CheckConstraint(
            "length(trim(idempotency_key)) > 0",
            name="ck_payment_refunds_idempotency_key",
        ),
        CheckConstraint(
            """
            provider_refund_reference IS NULL
            OR length(trim(provider_refund_reference)) > 0
            """,
            name="ck_payment_refunds_provider_reference",
        ),
        CheckConstraint(
            """
            reason IS NULL
            OR length(trim(reason)) > 0
            """,
            name="ck_payment_refunds_reason",
        ),
        CheckConstraint(
            """
            failure_reason IS NULL
            OR length(trim(failure_reason)) > 0
            """,
            name="ck_payment_refunds_failure_reason",
        ),
        CheckConstraint(
            """
            (succeeded_at IS NULL OR succeeded_at >= created_at)
            AND
            (failed_at IS NULL OR failed_at >= created_at)
            """,
            name="ck_payment_refunds_maintain_chronology",
        ),
        CheckConstraint(
            f"""
            (
                status = '{PaymentRefundStatus.SUCCEEDED.value}'
                AND succeeded_at IS NOT NULL
                AND failed_at IS NULL
            )
            OR
            (
                status = '{PaymentRefundStatus.FAILED.value}'
                AND succeeded_at IS NULL
                AND failed_at IS NOT NULL
            )
            OR
            (
                status IN (
                    '{PaymentRefundStatus.PENDING.value}',
                    '{PaymentRefundStatus.CANCELLED.value}'
                )
                AND succeeded_at IS NULL
                AND failed_at IS NULL
            )
            """,
            name="ck_payment_refunds_terminal_timestamps",
        ),

        UniqueConstraint(
            "provider",
            "provider_refund_reference",
            name="uq_payment_refunds_provider_reference",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    provider: Mapped[PaymentProvider] = mapped_column(
        nullable=False,
    )

    provider_refund_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        unique=True,
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    status: Mapped[PaymentRefundStatus] = mapped_column(
        nullable=False,
        default=PaymentRefundStatus.PENDING,
        server_default=PaymentRefundStatus.PENDING.value,
    )

    # Explanation of why the refund was requested.
    reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    # Explanation of why the provider rejected or failed the refund.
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

    succeeded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    failed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    payment: Mapped["Payment"] = relationship(
        back_populates="refunds",
    )


class PaymentWebhookEvent(db.Model):
    """Durable inbox record for an authenticated provider event."""

    __tablename__ = "payment_webhook_events"

    __table_args__ = (
        CheckConstraint(
            "length(trim(provider_event_id)) > 0",
            name="ck_payment_webhook_events_provider_event_id",
        ),
        CheckConstraint(
            "length(trim(event_type)) > 0",
            name="ck_payment_webhook_events_event_type",
        ),
        CheckConstraint(
            "length(payload_hash) = 64 "
            "AND payload_hash = lower(payload_hash)",
            name="ck_payment_webhook_events_payload_hash",
        ),
        CheckConstraint(
            "length(trim(lease_owner)) > 0 OR lease_owner IS NULL",
            name="ck_payment_webhook_events_lease_owner",
        ),
        CheckConstraint(
            "processing_error IS NULL "
            "OR length(trim(processing_error)) > 0",
            name="ck_payment_webhook_events_last_error",
        ),
        CheckConstraint(
            "attempts >= 0 "
            "AND max_attempts > 0 "
            "AND attempts <= max_attempts",
            name="ck_payment_webhook_events_attempt_limits",
        ),
        CheckConstraint(
            f"""
            (
                status = '{PaymentWebhookStatus.PROCESSING.value}'
                AND lease_owner IS NOT NULL
                AND lease_token IS NOT NULL
                AND lease_expires_at IS NOT NULL
            )
            OR
            (
                status <> '{PaymentWebhookStatus.PROCESSING.value}'
                AND lease_owner IS NULL
                AND lease_token IS NULL
                AND lease_expires_at IS NULL
            )
            """,
            name="ck_payment_webhook_events_lease_state",
        ),
        CheckConstraint(
            f"""
            (
                status = '{PaymentWebhookStatus.PROCESSED.value}'
                AND processed_at IS NOT NULL
                AND ignored_at IS NULL
                AND dead_lettered_at IS NULL
            )
            OR
            (
                status = '{PaymentWebhookStatus.IGNORED.value}'
                AND processed_at IS NULL
                AND ignored_at IS NOT NULL
                AND dead_lettered_at IS NULL
            )
            OR
            (
                status = '{PaymentWebhookStatus.DEAD_LETTER.value}'
                AND processed_at IS NULL
                AND ignored_at IS NULL
                AND dead_lettered_at IS NOT NULL
            )
            OR
            (
                status IN (
                    '{PaymentWebhookStatus.PENDING.value}',
                    '{PaymentWebhookStatus.PROCESSING.value}'
                )
                AND processed_at IS NULL
                AND ignored_at IS NULL
                AND dead_lettered_at IS NULL
            )
            """,
            name="ck_payment_webhook_events_terminal_timestamps",
        ),
        CheckConstraint(
            "available_at >= received_at",
            name="ck_payment_webhook_events_available_at_chronology",
        ),
        CheckConstraint(
            """
            last_attempt_at IS NULL
            OR last_attempt_at >= received_at
            """,
            name="ck_payment_webhook_events_last_attempt_chronology",
        ),
        CheckConstraint(
            """
            lease_expires_at IS NULL
            OR (
                last_attempt_at IS NOT NULL
                AND lease_expires_at > last_attempt_at
            )
            """,
            name="ck_payment_webhook_events_lease_chronology",
        ),
        CheckConstraint(
            """
            (processed_at IS NULL OR processed_at >= received_at)
            AND
            (ignored_at IS NULL OR ignored_at >= received_at)
            AND
            (dead_lettered_at IS NULL OR dead_lettered_at >= received_at)
            """,
            name="ck_payment_webhook_events_terminal_chronology",
        ),

        UniqueConstraint(
            "provider",
            "provider_event_id",
            name="uq_payment_webhook_provider_event",
        ),

        Index(
            "ix_payment_webhook_events_ready",
            "available_at",
            "id",
            postgresql_where=text(f"status = '{PaymentWebhookStatus.PENDING.value}'"),
            sqlite_where=text(f"status = '{PaymentWebhookStatus.PENDING.value}'"),
        ),
        Index(
            "ix_payment_webhook_events_expired_lease",
            "lease_expires_at",
            "id",
            postgresql_where=text(
                f"status = '{PaymentWebhookStatus.PROCESSING.value}'",
            ),
            sqlite_where=text(f"status = '{PaymentWebhookStatus.PROCESSING.value}'"),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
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

    payload_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    signature_verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    status: Mapped[PaymentWebhookStatus] = mapped_column(
        nullable=False,
        default=PaymentWebhookStatus.PENDING,
        server_default=PaymentWebhookStatus.PENDING.value,
    )

    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=12,
        server_default="12",
    )

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    lease_owner: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    lease_token: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
    )

    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    ignored_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    dead_lettered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        "processing_error",
        Text,
        nullable=True,
    )

    payment: Mapped["Payment | None"] = relationship(
        back_populates="webhook_events",
    )
