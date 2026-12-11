from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.user import User


class AuthTokenPurpose(StrEnum):
    VERIFY_EMAIL = "verify_email"
    VERIFY_PHONE = "verify_phone"
    RESET_PASSWORD = "reset_password"
    CHANGE_EMAIL = "change_email"
    CHANGE_PHONE = "change_phone"
    REVERT_EMAIL_CHANGE = "revert_email_change"


class AuthToken(db.Model):
    __tablename__ = "auth_tokens"

    __table_args__ = (
        CheckConstraint(
            "length(trim(destination)) > 0 OR destination is NULL",
            name="ck_auth_tokens_destination",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="ck_auth_tokens_expiry",
        ),
        CheckConstraint(
            "used_at IS NULL OR revoked_at IS NULL",
            name="ck_auth_tokens_not_used_and_revoked",
        ),
        CheckConstraint(
            "used_at IS NULL OR used_at >= created_at",
            name="ck_auth_tokens_used_at_chronology",
        ),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_auth_tokens_revoked_at_chronology",
        ),

        Index(
            "uq_auth_tokens_outstanding_user_purpose",
            "user_id",
            "purpose",
            unique=True,
            postgresql_where=text(
                "used_at IS NULL AND revoked_at IS NULL",
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    purpose: Mapped[AuthTokenPurpose] = mapped_column(
        nullable=False,
    )

    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )

    destination: Mapped[str | None] = mapped_column(
        String(254),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped["User"] = relationship(
        back_populates="auth_tokens",
    )
