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
    aggregate_type: str | None = None,
    aggregate_id: int | str | None = None,
    max_attempts: int = 12,
) -> OutboxEvent:
    """
    Add an outbound event to the transactional outbox.

    The caller owns the transaction. This function flushes but never commits.

    `event_key` must be stable for the logical event. Retrying the same
    business operation with the same key returns the existing event.

    Reusing a key with a different event type, aggregate or payload is an
    error rather than silently discarding the new event.
    """

    if not isinstance(event_type, str) or not event_type.strip():
        raise ValueError("event_type must be a non-empty string.")

    if not isinstance(event_key, str) or not event_key.strip():
        raise ValueError("event_key must be a non-empty string.")

    if len(event_key) > 180:
        raise ValueError("event_key must not exceed 180 characters.")

    if not isinstance(payload, dict):
        raise ValueError("payload must be a dictionary.")

    if (
        not isinstance(max_attempts, int)
        or isinstance(max_attempts, bool)
        or max_attempts <= 0
    ):
        raise ValueError("max_attempts must be a positive integer.")

    existing = db.session.scalar(
        select(OutboxEvent).where(
            OutboxEvent.event_key == event_key
        )
    )

    if existing is not None:
        same_event = (
            existing.event_type == event_type
            and existing.payload == payload
            and existing.aggregate_type == aggregate_type
            and (
                str(existing.aggregate_id)
                if existing.aggregate_id is not None
                else None
            )
            == (
                str(aggregate_id)
                if aggregate_id is not None
                else None
            )
        )

        if not same_event:
            raise OutboxEventConflictError(
                "The outbox event key is already used by a different event."
            )

        return existing

    event = OutboxEvent(
        event_key=event_key,
        event_type=event_type,
        payload=payload,
        aggregate_type=aggregate_type,
        aggregate_id=(
            str(aggregate_id)
            if aggregate_id is not None
            else None
        ),
        max_attempts=max_attempts,
    )

    db.session.add(event)
    db.session.flush()

    return event