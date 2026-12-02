from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    func
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.user import User


class ModerationStatus(StrEnum):
    ACCEPTED = "accepted"
    DENIED = "denied"
    PENDING = "pending"


class Review(db.Model):
    __tablename__ = "reviews"

    __table_args__ = (
        CheckConstraint(
            """rating BETWEEN 1 AND 5""",
            name="ck_reviews_rating",
        ),
        CheckConstraint(
            """updated_at >= submitted_at""",
            name="ck_reviews_maintain_update_chronology",
        ),
        CheckConstraint(
            f"""
            (
                moderation_status = '{ModerationStatus.PENDING.value}'
                AND moderated_by_id IS NULL
                AND moderated_at IS NULL
            )
            OR
            (
                moderation_status IN ('{ModerationStatus.ACCEPTED.value}', '{ModerationStatus.DENIED.value}')
                AND moderated_by_id IS NOT NULL
                AND moderated_at IS NOT NULL
            )
            """,
            name="ck_reviews_moderation_consistency",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        unique=True,
    )

    moderated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    rating: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    body: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )

    moderation_status: Mapped[ModerationStatus] = mapped_column(
        nullable=False,
        index=True,
        default=ModerationStatus.PENDING,
        server_default=ModerationStatus.PENDING.value,
    )

    submitted_at: Mapped[datetime] = mapped_column(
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

    moderated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # One student to on review
    student: Mapped["User"] = relationship(
        foreign_keys=[student_id],
        back_populates="review",
    )

    # One admin to many reviews
    moderated_by: Mapped["User | None"] = relationship(
        foreign_keys=[moderated_by_id],
        back_populates="moderated_reviews",
    )


class ReviewEligibility(db.Model):
    __tablename__ = "review_eligibility"

    __table_args__ = (
        CheckConstraint(
            """
            (
                granted_by_id IS NULL
                AND granted_at IS NULL
                AND grant_reason IS NULL
            )
            OR
            (
                granted_by_id IS NOT NULL
                AND granted_at IS NOT NULL
            )
            """,
            name="ck_review_eligibility_grant_consistency",
        ),
        CheckConstraint(
            """
            (
                revoked_by_id IS NULL
                AND revoked_at IS NULL
                AND revocation_reason IS NULL
            )
            OR
            (
                revoked_by_id IS NOT NULL
                AND revoked_at IS NOT NULL
                AND granted_at IS NOT NULL
            )
            """,
            name="ck_review_eligibility_revocation_consistency",
        ),
        CheckConstraint(
            """
            revoked_at IS NULL OR revoked_at > granted_at
            """,
            name="ck_review_revocation_chronology_consistency",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        unique=True,
    )

    granted_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    revoked_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    granted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=func.now(),
        server_default=func.now(),
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    grant_reason: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )

    revocation_reason: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )

    # One student to one review eligibility
    student: Mapped["User"] = relationship(
        foreign_keys=[student_id],
        back_populates="review_eligibility",
    )

    # One granted_by to many review eligibility
    granted_by: Mapped["User"] = relationship(
        foreign_keys=[granted_by_id],
        back_populates="granted_review_eligibility",
    )

    # One revoked_by to many review eligibility
    revoked_by: Mapped["User | None"] = relationship(
        foreign_keys=[revoked_by_id],
        back_populates="revoked_review_eligibility",
    )
