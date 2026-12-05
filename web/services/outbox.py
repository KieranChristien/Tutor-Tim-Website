from __future__ import annotations

from typing import Any

from sqlalchemy import select

from web import db
from web.models.outbox import OutboxEvent


class OutboxEventConflictError(Exception):
    """Raised when an event key is reused for a different event."""


def enqueue_outbox_event(
        event_type: str,
        payload: dict[str, Any],
        *,
        event_key: str,
        aggregate_type: str,
        aggregate_id: int | str,
        max_attempts: int = 12,
        schema_version: int = 1,
) -> OutboxEvent:
    """
    Insert an idempotent outbox event.

    The caller owns the transaction. This function never commits.
    """

    if not isinstance(event_type, str) or not event_type.strip():
        raise ValueError("event_type must be non-empty.")

    if not isinstance(event_key, str) or not event_key.strip():
        raise ValueError("event_key must be non-empty.")

    if len(event_key) > 160:
        raise ValueError("event_key cannot exceed 160 characters.")

    if not isinstance(aggregate_type, str) or not aggregate_type.strip():
        raise ValueError("aggregate_type must be non-empty.")

    if len(aggregate_type) > 100:
        raise ValueError("aggregate_type cannot exceed 100 characters.")

    if aggregate_id is None or not str(aggregate_id).strip():
        raise ValueError("aggregate_id must be non-empty.")

    if len(str(aggregate_id)) > 64:
        raise ValueError("aggregate_id cannot exceed 64 characters.")

    if not isinstance(payload, dict):
        raise ValueError("payload must be a dictionary.")

    if (
            not isinstance(max_attempts, int)
            or isinstance(max_attempts, bool)
            or max_attempts <= 0
    ):
        raise ValueError("max_attempts must be a positive integer.")

    if (
            not isinstance(schema_version, int)
            or isinstance(schema_version, bool)
            or schema_version <= 0
    ):
        raise ValueError("schema_version must be a positive integer.")

    aggregate_id = str(aggregate_id)

    existing = db.session.scalar(
        select(OutboxEvent)
        .where(OutboxEvent.event_key == event_key)
        .with_for_update()
    )

    if existing is not None:
        same_event = (
                existing.event_type == event_type
                and existing.payload == payload
                and existing.aggregate_type == aggregate_type
                and existing.aggregate_id == aggregate_id
                and existing.schema_version == schema_version
        )

        if not same_event:
            raise OutboxEventConflictError(
                "The event key is already associated with a different event."
            )

        return existing

    event = OutboxEvent(
        event_key=event_key,
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=payload,
        max_attempts=max_attempts,
        schema_version=schema_version,
    )

    db.session.add(event)
    db.session.flush()

    return event
