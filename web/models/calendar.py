from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.lesson import Lesson


class CalendarProvider(StrEnum):
    GOOGLE = "google"


class CalendarConnection(db.Model):
    __tablename__ = "calendar_connections"

    __table_args__ = (
        CheckConstraint(
            "length(trim(google_account_email)) > 0",
            name="ck_calendar_connections_google_account_email_not_empty",
        ),
        CheckConstraint(
            "google_account_email = lower(google_account_email)",
            name="ck_calendar_connections_google_account_email_normalized",
        ),
        CheckConstraint(
            "length(trim(google_calendar_id)) > 0",
            name="ck_calendar_connections_google_calendar_id_not_empty",
        ),
        CheckConstraint(
            "length(trim(last_sync_error)) > 0 OR last_sync_error IS NULL",
            name="ck_calendar_connections_last_sync_error",
        ),
        CheckConstraint(
            "length(trim(sync_token)) > 0 OR sync_token IS NULL",
            name="ck_calendar_connections_sync_token",
        ),
        CheckConstraint(
            """last_synced_at IS NULL OR last_synced_at >= connected_at""",
            name="ck_calendar_connection_sync_chronology",
        ),
        CheckConstraint(
            """
            last_sync_attempt_at IS NULL
            OR last_sync_attempt_at >= connected_at
            """,
            name="ck_calendar_connection_sync_attempt_chronology",
        ),

        UniqueConstraint(
            "provider",
            "google_account_email",
            "google_calendar_id",
            name="uq_calendar_connection_provider_account_calendar",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    provider: Mapped[CalendarProvider] = mapped_column(
        nullable=False,
    )

    google_account_email: Mapped[str] = mapped_column(
        String(254),
        nullable=False,
    )

    google_calendar_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    refresh_token_encrypted: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    scopes: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )

    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_sync_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_sync_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    sync_token: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    lessons: Mapped[list["Lesson"]] = relationship(
        back_populates="calendar_connection",
        order_by="Lesson.id",
    )
