from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    JSON,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.user import User


class NotificationChannel(StrEnum):
    EMAIL = "email"
    SMS = "sms"


class NotificationStatus(StrEnum):
    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AuthNotificationTemplate(StrEnum):
    EMAIL_CHANGE_CONFIRMATION = "auth.email_change_confirmation"
    EMAIL_CHANGE_RECOVERY = "auth.email_change_recovery"
    EMAIL_VERIFICATION = "auth.email_verification"
    PHONE_VERIFICATION = "auth.phone_verification"
    PASSWORD_RESET = "auth.password_reset"
    PASSWORD_CHANGE_ALERT = "auth.password_change_alert"


class Notification(db.Model):
    __tablename__ = "notifications"

    __table_args__ = (
        CheckConstraint(
            "length(trim(recipient)) > 0",
            name="ck_notifications_recipient_not_empty",
        ),
        CheckConstraint(
            "length(trim(last_error)) > 0 OR last_error IS NULL",
            name="ck_notifications_last_error",
        ),
        CheckConstraint(
            """length(trim(idempotency_key)) > 0""",
            name="ck_notifications_idempotency_key",
        ),
        CheckConstraint(
            "attempts >= 0",
            name="ck_notifications_attempts",
        ),
        CheckConstraint(
            "length(trim(template_key)) > 0",
            name="ck_notifications_template_key",
        ),
        CheckConstraint(
            """
            attempts >= 0
            AND max_attempts > 0
            AND attempts <= max_attempts
            """,
            name="ck_notifications_attempt_limits",
        ),
        CheckConstraint(
            f"""
        (
            status = '{NotificationStatus.SENDING.value}'
            AND lease_owner IS NOT NULL
            AND lease_token IS NOT NULL
            AND lease_expires_at IS NOT NULL
        )
        OR
        (
            status <> '{NotificationStatus.SENDING.value}'
            AND lease_owner IS NULL
            AND lease_token IS NULL
            AND lease_expires_at IS NULL
        )
        """,
            name="ck_notifications_lease_state",
        ),
        CheckConstraint(
            f"""
        (
            status = '{NotificationStatus.SENT.value}'
            AND sent_at IS NOT NULL
        )
        OR
        (
            status <> '{NotificationStatus.SENT.value}'
            AND sent_at IS NULL
        )
        """,
            name="ck_notifications_sent_at_status",
        ),
        CheckConstraint(
            """
            last_attempt_at IS NULL
            OR last_attempt_at >= created_at
            """,
            name="ck_notifications_last_attempt_chronology",
        ),
        CheckConstraint(
            """
            sent_at IS NULL
            OR sent_at >= created_at
            """,
            name="ck_notifications_sent_at_chronology",
        ),
        CheckConstraint(
            """
            lease_expires_at IS NULL
            OR (
                last_attempt_at IS NOT NULL
                AND lease_expires_at > last_attempt_at
            )
            """,
            name="ck_notifications_lease_chronology",
        ),

        Index(
            "ix_notifications_ready",
            "available_at",
            "scheduled_at",
            "id",
            postgresql_where=text(f"status = '{NotificationStatus.PENDING.value}'"),
            sqlite_where=text(f"status = '{NotificationStatus.PENDING.value}'"),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    channel: Mapped[NotificationChannel] = mapped_column(
        nullable=False,
    )

    recipient: Mapped[str] = mapped_column(
        String(254),
        nullable=False,
    )

    template_key: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    payload: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )

    status: Mapped[NotificationStatus] = mapped_column(
        nullable=False,
        default=NotificationStatus.PENDING,
        server_default=NotificationStatus.PENDING.value,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        unique=True,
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
        default=8,
        server_default="8",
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

    scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    provider_message_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    user: Mapped["User | None"] = relationship(
        back_populates="notifications",
    )
