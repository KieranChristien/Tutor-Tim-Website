from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.auth import AuthToken
    from web.models.lesson import Lesson
    from web.models.package import CreditTransaction, StudentPackage
    from web.models.review import Review


class UserRole(StrEnum):
    ADMIN = "admin"
    STUDENT = "student"


class User(db.Model):
    __tablename__ = "users"

    __table_args__ = (
        CheckConstraint(
            """
            email IS NOT NULL 
            OR phone_number IS NOT NULL
            OR anonymized_at IS NOT NULL
            """,
            name="ck_users_email_or_phone_number",
        ),
        CheckConstraint(
            """
            updated_at >= created_at
            AND archived_at >= updated_at
            """,
            name="ck_users_maintain_chronology",
        ),
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_users_name_not_empty",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True
    )

    name: Mapped[str] = mapped_column(
        String(250),
        nullable=False,
    )

    email: Mapped[str | None] = mapped_column(
        String(254),
        nullable=True,
        unique=True,
    )

    phone_number: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        unique=True,
    )

    password_hash: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
    )

    role: Mapped[UserRole] = mapped_column(
        nullable=False,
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

    anonymized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Many auth tokens to one student
    auth_tokens: Mapped[list["AuthToken"]] = relationship(
        back_populates="user",
    )

    # Many created lessons to one user
    created_lessons: Mapped[list["Lesson"]] = relationship(
        foreign_keys="Lesson.created_by_id",
        back_populates="created_by",
        order_by="Lesson.id",
    )

    # Many transactions to one user
    created_transactions: Mapped[list["CreditTransaction"]] = relationship(
        foreign_keys="CreditTransaction.created_by_id",
        back_populates="created_by",
        order_by="CreditTransaction.id",
    )

    # Many lessons to one student
    lessons: Mapped[list["Lesson"]] = relationship(
        foreign_keys="Lesson.student_id",
        back_populates="student",
        order_by="Lesson.id",
    )

    # Many student packages to one student
    student_packages: Mapped[list["StudentPackage"]] = relationship(
        back_populates="student",
        order_by="StudentPackage.id",
    )

    # One review to one student
    review: Mapped["Review | None"] = relationship(
        foreign_keys="Review.student_id",
        back_populates="student",
        uselist=False,
    )
