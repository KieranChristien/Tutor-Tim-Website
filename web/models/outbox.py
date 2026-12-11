from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    JSON,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from web import db


class OutboxStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    DEAD_LETTER = "dead_letter"


class OutboxEvent(db.Model):
    """Transactional outbox for reliable event delivery."""

    __tablename__ = "outbox_events"

    __table_args__ = (
        CheckConstraint(
            "length(trim(event_type)) > 0",
            name="ck_outbox_events_event_type",
        ),
        CheckConstraint(
            "length(trim(aggregate_type)) > 0",
            name="ck_outbox_events_aggregate_type",
        ),
        CheckConstraint(
            "length(trim(aggregate_id)) > 0",
            name="ck_outbox_events_aggregate_id",
        ),
        CheckConstraint(
            "length(trim(event_key)) > 0",
            name="ck_outbox_events_event_key",
        ),
        CheckConstraint(
            "schema_version > 0",
            name="ck_outbox_events_schema_version",
        ),
        CheckConstraint(
            "attempts >= 0 "
            "AND max_attempts > 0 "
            "AND attempts <= max_attempts",
            name="ck_outbox_events_attempt_limits",
        ),
        CheckConstraint(
            "last_error IS NULL OR length(trim(last_error)) > 0",
            name="ck_outbox_events_last_error",
        ),
        CheckConstraint(
            f"""
            (
                status = '{OutboxStatus.PROCESSING.value}'
                AND lease_owner IS NOT NULL
                AND lease_token IS NOT NULL
                AND lease_expires_at IS NOT NULL
            )
            OR
            (
                status <> '{OutboxStatus.PROCESSING.value}'
                AND lease_owner IS NULL
                AND lease_token IS NULL
                AND lease_expires_at IS NULL
            )
            """,
            name="ck_outbox_events_lease_state",
        ),
        CheckConstraint(
            f"""
            (
                status = '{OutboxStatus.PROCESSED.value}'
                AND processed_at IS NOT NULL
                AND dead_lettered_at IS NULL
            )
            OR
            (
                status = '{OutboxStatus.DEAD_LETTER.value}'
                AND processed_at IS NULL
                AND dead_lettered_at IS NOT NULL
            )
            OR
            (
                status IN (
                    '{OutboxStatus.PENDING.value}',
                    '{OutboxStatus.PROCESSING.value}'
                )
                AND processed_at IS NULL
                AND dead_lettered_at IS NULL
            )
            """,
            name="ck_outbox_events_terminal_timestamps",
        ),
        UniqueConstraint(
            "event_key",
            name="uq_outbox_events_event_key",
        ),
        CheckConstraint(
            "available_at >= created_at",
            name="ck_outbox_events_available_at_chronology",
        ),
        CheckConstraint(
            """
            last_attempt_at IS NULL
            OR last_attempt_at >= created_at
            """,
            name="ck_outbox_events_last_attempt_chronology",
        ),
        CheckConstraint(
            """
            lease_expires_at IS NULL
            OR (
                last_attempt_at IS NOT NULL
                AND lease_expires_at > last_attempt_at
            )
            """,
            name="ck_outbox_events_lease_chronology",
        ),
        CheckConstraint(
            """
            processed_at IS NULL
            OR processed_at >= created_at
            """,
            name="ck_outbox_events_processed_at_chronology",
        ),
        CheckConstraint(
            """
            dead_lettered_at IS NULL
            OR dead_lettered_at >= created_at
            """,
            name="ck_outbox_events_dead_lettered_at_chronology",
        ),

        Index(
            "ix_outbox_events_ready",
            "available_at",
            "id",
            postgresql_where=text(f"status = '{OutboxStatus.PENDING.value}'"),
            sqlite_where=text(f"status = '{OutboxStatus.PENDING.value}'"),
        ),
        Index(
            "ix_outbox_events_expired_lease",
            "lease_expires_at",
            "id",
            postgresql_where=text(f"status = '{OutboxStatus.PROCESSING.value}'"),
            sqlite_where=text(f"status = '{OutboxStatus.PROCESSING.value}'"),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    event_key: Mapped[str] = mapped_column(
        String(160),
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    aggregate_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    aggregate_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    payload: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )

    schema_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    correlation_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    causation_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    status: Mapped[OutboxStatus] = mapped_column(
        nullable=False,
        default=OutboxStatus.PENDING,
        server_default=OutboxStatus.PENDING.value,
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

    created_at: Mapped[datetime] = mapped_column(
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

    dead_lettered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
