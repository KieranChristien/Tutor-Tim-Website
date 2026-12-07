from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    column,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.calendar import CalendarConnection
    from web.models.package import CreditTransaction, StudentPackage, Package
    from web.models.user import User


class LessonStatus(StrEnum):
    BOOKED = "booked"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class CalendarSyncStatus(StrEnum):
    PENDING = "pending"
    SYNCED = "synced"
    FAILED = "failed"


class LessonHistoryType(StrEnum):
    BOOKED = "booked"
    RESCHEDULED = "rescheduled"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    NO_SHOW = "no_show"
    STATUS_CHANGED = "status_changed"
    CALENDAR_SYNC_FAILED = "calendar_sync_failed"


class Lesson(db.Model):
    __tablename__ = "lessons"

    __table_args__ = (
        CheckConstraint(
            "length(trim(internal_notes)) > 0 OR internal_notes IS NULL",
            name="ck_lessons_internal_notes",
        ),
        CheckConstraint(
            "length(trim(google_event_id)) > 0 OR google_event_id IS NULL",
            name="ck_lessons_google_event_id_not_empty",
        ),
        CheckConstraint(
            """end_at > start_at""",
            name="ck_lessons_maintain_time_chronology",
        ),
        CheckConstraint(
            "updated_at >= created_at",
            name="ck_lessons_updated_at_chronology",
        ),

        CheckConstraint(
            "archived_at IS NULL OR archived_at >= updated_at",
            name="ck_lessons_archived_at_chronology",
        ),
        CheckConstraint(
            f"""
            (status = '{LessonStatus.CANCELLED.value}' AND cancelled_at IS NOT NULL)
            OR
            (status <> '{LessonStatus.CANCELLED.value}' AND cancelled_at IS NULL)
            """,
            name="ck_lessons_cancellation_timestamp",
        ),
        CheckConstraint(
            """
            (calendar_connection_id IS NULL AND google_event_id IS NULL)
            OR
            (calendar_connection_id IS NOT NULL AND google_event_id IS NOT NULL)
            """,
            name="ck_lessons_calendar_reference",
        ),
        CheckConstraint(
            f"""
            calendar_sync_status <> '{CalendarSyncStatus.SYNCED.value}'
            OR (
                calendar_connection_id IS NOT NULL
                AND google_event_id IS NOT NULL
            )
            """,
            name="ck_lessons_synced_has_calendar_event",
        ),
        CheckConstraint(
            f"""
        (
            status <> '{LessonStatus.CANCELLED.value}'
            AND credit_refund_eligible = false
            AND credit_refund_decided_at IS NULL
        )
        OR
        (
            status = '{LessonStatus.CANCELLED.value}'
            AND cancelled_at IS NOT NULL
            AND credit_refund_decided_at IS NOT NULL
            AND credit_refund_decided_at >= cancelled_at
        )
        """,
            name="ck_lessons_credit_refund_decision",
        ),

        UniqueConstraint(
            "calendar_connection_id",
            "google_event_id",
            name="uq_lessons_calendar_connection_event",
        ),

        ExcludeConstraint(
            (
                func.tstzrange(
                    column("start_at"),
                    column("end_at"),
                    "[)",
                ),
                "&&",
            ),
            where=text(f"status <> '{LessonStatus.CANCELLED.value}'"),
            name="ex_lessons_no_overlapping_active_times",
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

    created_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    lesson_type_id: Mapped[int] = mapped_column(
        ForeignKey("lesson_types.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    calendar_connection_id: Mapped[int | None] = mapped_column(
        ForeignKey("calendar_connections.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    start_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    end_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    status: Mapped[LessonStatus] = mapped_column(
        nullable=False,
    )

    internal_notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    google_event_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    calendar_sync_status: Mapped[CalendarSyncStatus] = mapped_column(
        nullable=False,
        default=CalendarSyncStatus.PENDING,
        server_default=CalendarSyncStatus.PENDING.value,
    )

    credit_refund_eligible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )

    credit_refund_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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

    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # One student to many lessons
    student: Mapped["User"] = relationship(
        foreign_keys=[student_id],
        back_populates="lessons",
    )

    # One creator to many lessons
    created_by: Mapped["User"] = relationship(
        foreign_keys=[created_by_id],
        back_populates="created_lessons",
    )

    # Many transactions to one lesson
    credit_transactions: Mapped[list["CreditTransaction"]] = relationship(
        back_populates="lesson",
        order_by="CreditTransaction.id",
    )

    # One lesson type to many lessons
    lesson_type: Mapped["LessonType"] = relationship(
        back_populates="lessons",
    )

    calendar_connection: Mapped["CalendarConnection | None"] = relationship(
        back_populates="lessons",
    )

    history: Mapped[list["LessonHistory"]] = relationship(
        back_populates="lesson",
        order_by="LessonHistory.created_at",
        passive_deletes="all",
    )


class LessonType(db.Model):
    __tablename__ = "lesson_types"

    __table_args__ = (
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_lesson_type_name_not_empty",
        ),
        CheckConstraint(
            "length(trim(description)) > 0 OR description IS NULL",
            name="ck_lesson_types_description",
        ),
        CheckConstraint(
            """duration_minutes > 0 AND slot_interval_minutes > 0""",
            name="ck_lesson_types_positive_durations",
        ),
        CheckConstraint(
            """duration_minutes <= slot_interval_minutes""",
            name="ck_lesson_types_duration_within_interval",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(250),
        nullable=False,
        unique=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    duration_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    slot_interval_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=60,
        server_default="60",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )

    # Many lessons to one lesson type
    lessons: Mapped[list["Lesson"]] = relationship(
        back_populates="lesson_type",
        order_by="Lesson.id",
    )

    # Many packages to one lesson type
    packages: Mapped[list["Package"]] = relationship(
        back_populates="lesson_type",
        order_by="Package.id",
    )

    # Many packages to one lesson type
    student_packages: Mapped[list["StudentPackage"]] = relationship(
        back_populates="lesson_type",
        order_by="StudentPackage.id",
    )


class LessonHistory(db.Model):
    __tablename__ = "lesson_history"

    __table_args__ = (
        CheckConstraint(
            "length(trim(reason)) > 0 OR reason IS NULL",
            name="ck_lesson_history_reason",
        ),
        CheckConstraint(
            """
            (
                old_start_at IS NULL
                AND old_end_at IS NULL
            )
            OR
            (
                old_start_at IS NOT NULL
                AND old_end_at IS NOT NULL
                AND old_end_at > old_start_at
            )
            """,
            name="ck_lesson_history_old_time_chronology",
        ),
        CheckConstraint(
            """
            (
                new_start_at IS NULL
                AND new_end_at IS NULL
            )
            OR
            (
                new_start_at IS NOT NULL
                AND new_end_at IS NOT NULL
                AND new_end_at > new_start_at
            )
            """,
            name="ck_lesson_history_new_time_chronology",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    lesson_id: Mapped[int] = mapped_column(
        ForeignKey("lessons.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    event_type: Mapped[LessonHistoryType] = mapped_column(
        nullable=False,
    )

    old_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    old_end_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    new_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    new_end_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    old_status: Mapped[LessonStatus | None] = mapped_column(
        nullable=True,
    )

    new_status: Mapped[LessonStatus | None] = mapped_column(
        nullable=True,
    )

    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    details: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    lesson: Mapped["Lesson"] = relationship(
        back_populates="history",
    )

    actor: Mapped["User | None"] = relationship(
        foreign_keys=[actor_user_id],
        back_populates="lesson_history_actions",
    )
