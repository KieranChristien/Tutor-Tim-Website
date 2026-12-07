from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from web import db

if TYPE_CHECKING:
    from web.models.user import User


class AuditActorType(StrEnum):
    USER = "user"
    UNAUTHENTICATED = "unauthenticated"
    SYSTEM = "system"
    PAYMENT_PROVIDER = "payment_provider"


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    __table_args__ = (
        CheckConstraint(
            "length(trim(entity_type)) > 0",
            name="ck_audit_logs_entity_type_not_empty",
        ),
        CheckConstraint(
            "length(trim(action)) > 0",
            name="ck_audit_logs_action_not_empty",
        ),
        CheckConstraint(
            "length(trim(entity_id)) > 0",
            name="ck_audit_logs_entity_id_not_empty",
        ),
        CheckConstraint(
            "length(trim(ip_address)) > 0 OR ip_address IS NULL",
            name="ck_audit_logs_ip_address",
        ),
        CheckConstraint(
            "length(trim(user_agent)) > 0 OR user_agent IS NULL",
            name="ck_audit_logs_user_agent",
        ),
        CheckConstraint(
            f"""
            (
                actor_type = '{AuditActorType.USER.value}'
                AND actor_user_id IS NOT NULL
            )
            OR
            (
                actor_type <> '{AuditActorType.USER.value}'
                AND actor_user_id IS NULL
            )
            """,
            name="ck_audit_logs_actor_identity",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    actor_type: Mapped[AuditActorType] = mapped_column(
        nullable=False,
    )

    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    entity_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    entity_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    old_values: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    new_values: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    metadata_: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
    )

    user_agent: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=func.now(),
        server_default=func.now(),
    )

    actor: Mapped["User | None"] = relationship(
        foreign_keys=[actor_user_id],
        back_populates="audit_actions",
    )
