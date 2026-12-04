from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Integer,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    column,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from web import db


class AvailabilityRule(db.Model):
    __tablename__ = "availability_rules"

    __table_args__ = (
        CheckConstraint(
            """0 <= weekday <= 6""",
            name="ck_availability_rules_weekday",
        ),
        CheckConstraint(
            """end_time > start_time""",
            name="ck_availability_rules_maintain_time_chronology",
        ),

        UniqueConstraint(
            "weekday",
            "start_time",
            "end_time",
            name="uq_availability_rules_weekday_time_range",
        ),

        ExcludeConstraint(
            (column("weekday"), "="),
            (
                func.tstzrange(
                    column("start_at"),
                    column("end_at"),
                    "[)",
                ),
                "&&",
            ),
            name="ex_availability_rules_no_overlapping_active_times",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    # Monday = 0, Sunday = 6 (Python weekday convention).
    weekday: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )

    start_time: Mapped[dt.time] = mapped_column(
        Time(),
        nullable=False,
    )

    end_time: Mapped[dt.time] = mapped_column(
        Time(),
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )


class AvailabilityException(db.Model):
    __tablename__ = "availability_exceptions"

    __table_args__ = (
        CheckConstraint(
            "length(trim(reason)) > 0 OR reason IS NULL",
            name="ck_availability_exceptions_reason",
        ),
        CheckConstraint(
            """
            (start_time IS NULL AND end_time IS NULL)
            OR
            (
                start_time IS NOT NULL
                AND end_time IS NOT NULL
                AND end_time > start_time
            )
            """,
            name="ck_availability_exceptions_time_range",
        ),

        ExcludeConstraint(
            (column("date"), "="),
            (
                func.tstzrange(
                    column("start_at"),
                    column("end_at"),
                    "[)",
                ),
                "&&",
            ),
            name="ex_availability_exception_no_overlapping_active_times",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    reason: Mapped[str | None] = mapped_column(
        String(250),
        nullable=True,
    )

    date: Mapped[dt.date] = mapped_column(
        Date(),
        nullable=False,
        index=True,
    )

    start_time: Mapped[dt.time | None] = mapped_column(
        Time(),
        nullable=True,
    )

    end_time: Mapped[dt.time | None] = mapped_column(
        Time(),
        nullable=True,
    )

    is_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )
