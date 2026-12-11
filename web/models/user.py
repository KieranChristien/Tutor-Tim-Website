from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from flask_login import UserMixin
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.audit_log import AuditLog
    from web.models.auth import AuthToken
    from web.models.lesson import Lesson, LessonHistory
    from web.models.notification import Notification
    from web.models.package import CreditTransaction, StudentPackage
    from web.models.payment import Payment
    from web.models.review import Review, ReviewEligibilityEvent


class UserRole(StrEnum):
    ADMIN = "admin"
    STUDENT = "student"


class User(UserMixin, db.Model):
    __tablename__ = "users"

    __table_args__ = (
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_users_name_not_empty",
        ),
        CheckConstraint(
            "email = lower(email)",
            name="ck_users_email_normalized",
        ),
        CheckConstraint(
            """
            email IS NOT NULL 
            OR phone_number IS NOT NULL
            OR anonymized_at IS NOT NULL
            """,
            name="ck_users_email_or_phone_number",
        ),
        CheckConstraint(
            "updated_at >= created_at",
            name="ck_users_updated_at_after_created_at",
        ),
        CheckConstraint(
            """
            deleted_at IS NULL
            OR deleted_at >= updated_at
            """,
            name="ck_users_deleted_at_after_updated_at",
        ),
        CheckConstraint(
            """
            anonymized_at IS NULL
            OR (
                deleted_at IS NOT NULL
                AND anonymized_at >= deleted_at
            )
            """,
            name="ck_users_anonymized_at_after_deleted_at",
        ),
        CheckConstraint(
            """
            password_reset_required_at IS NULL 
            OR password_reset_required_at >= created_at
            """,
            name="ck_users_password_reset_required_at_after_created_at",
        ),

        UniqueConstraint(
            "email",
            name="uq_users_email",
        ),
        UniqueConstraint(
            "phone_number",
            name="uq_users_phone_number",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(250),
        nullable=False,
    )

    email: Mapped[str | None] = mapped_column(
        String(254),
        nullable=True,
    )

    phone_number: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )

    password_hash: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
    )

    session_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    role: Mapped[UserRole] = mapped_column(
        nullable=False,
        default=UserRole.STUDENT,
        server_default=UserRole.STUDENT.value,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )

    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    last_login_at: Mapped[datetime | None] = mapped_column(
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

    password_reset_required_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    anonymized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Many auth tokens to one user
    auth_tokens: Mapped[list["AuthToken"]] = relationship(
        back_populates="user",
    )

    # Many audit actions to one user
    audit_actions: Mapped[list["AuditLog"]] = relationship(
        foreign_keys="AuditLog.actor_user_id",
        back_populates="actor",
        order_by="AuditLog.created_at",
    )

    # Many lessons to one student
    lessons: Mapped[list["Lesson"]] = relationship(
        foreign_keys="Lesson.student_id",
        back_populates="student",
        order_by="Lesson.created_at",
    )

    # Many created lessons to one user
    created_lessons: Mapped[list["Lesson"]] = relationship(
        foreign_keys="Lesson.created_by_id",
        back_populates="created_by",
        order_by="Lesson.created_at",
    )

    # Many lessons history actions to one user
    lesson_history_actions: Mapped[list["LessonHistory"]] = relationship(
        foreign_keys="LessonHistory.actor_user_id",
        back_populates="actor",
        order_by="LessonHistory.created_at",
    )

    # Many student packages to one student
    student_packages: Mapped[list["StudentPackage"]] = relationship(
        back_populates="student",
        order_by="StudentPackage.purchased_at",
    )

    # Many transactions to one user
    created_transactions: Mapped[list["CreditTransaction"]] = relationship(
        foreign_keys="CreditTransaction.created_by_id",
        back_populates="created_by",
        order_by="CreditTransaction.created_at",
    )

    # One review to one student
    review: Mapped["Review | None"] = relationship(
        foreign_keys="Review.student_id",
        back_populates="student",
        uselist=False,
    )

    # Many moderated reviews to one admin
    moderated_reviews: Mapped[list["Review"]] = relationship(
        foreign_keys="Review.moderated_by_id",
        back_populates="moderated_by",
        order_by="Review.id",
    )

    # Many review eligibility events to one student
    review_eligibility_events: Mapped[list["ReviewEligibilityEvent"]] = relationship(
        foreign_keys="ReviewEligibilityEvent.student_id",
        back_populates="student",
        order_by="ReviewEligibilityEvent.occurred_at",
    )

    # Many review eligibility actions to one actor
    review_eligibility_actions: Mapped[list["ReviewEligibilityEvent"]] = relationship(
        foreign_keys="ReviewEligibilityEvent.actor_user_id",
        back_populates="actor",
        order_by="ReviewEligibilityEvent.occurred_at",
    )

    created_payments: Mapped[list["Payment"]] = relationship(
        foreign_keys="Payment.created_by_id",
        back_populates="created_by",
        order_by="Payment.id",
    )

    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user",
        order_by="Notification.created_at",
    )
