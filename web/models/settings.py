from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Boolean,
    CheckConstraint,
    Integer,
    String,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from web import db


class TutorSetting(db.Model):
    __tablename__ = "tutor_settings"

    __table_args__ = (
        CheckConstraint(
            "id = 1",
            name="ck_tutor_settings_singleton",
        ),
        CheckConstraint(
            "length(trim(timezone)) > 0",
            name="ck_tutor_settings_timezone",
        ),
        CheckConstraint(
            """minimum_notice_minutes >= 0""",
            name="ck_tutor_settings_minimum_notice_minutes",
        ),
        CheckConstraint(
            """maximum_advance_days >= 0""",
            name="ck_tutor_settings_maximum_advance_days",
        ),
        CheckConstraint(
            """credit_refund_notice_hours >= 0""",
            name="ck_tutor_settings_credit_refund_notice_hours",
        ),
        CheckConstraint(
            """updated_at >= created_at""",
            name="ck_tutor_settings_maintain_update_chronology",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=False,
    )

    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    minimum_notice_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    maximum_advance_days: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    credit_refund_notice_hours: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    booking_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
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
