from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select

from web import db
from web.models.notification import Notification
from web.models.outbox import OutboxEvent
from web.models.payment import PaymentWebhookEvent

DEFAULT_LEASE_SECONDS = 60
DEFAULT_BASE_RETRY_SECONDS = 5
DEFAULT_MAX_RETRY_SECONDS = 3600


class QueueLeaseError(Exception):
    """Base exception for queue lease operations."""


class LeaseLostError(QueueLeaseError):
    """Raised when a worker no longer owns the job lease."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _new_lease_token() -> str:
    return str(uuid.uuid4())


def _retry_delay(
        attempts: int,
        *,
        base_seconds: int = DEFAULT_BASE_RETRY_SECONDS,
        max_seconds: int = DEFAULT_MAX_RETRY_SECONDS,
) -> int:
    """Return capped exponential backoff with jitter."""

    exponent = max(0, attempts - 1)
    delay = min(max_seconds, base_seconds * (2 ** exponent))

    # Jitter avoids many failed jobs being retried at exactly the same time.
    return max(1, int(delay * random.uniform(0.8, 1.2)))


def _validate_batch_size(batch_size: int) -> None:
    if (
            not isinstance(batch_size, int)
            or isinstance(batch_size, bool)
            or not 1 <= batch_size <= 500
    ):
        raise ValueError("batch_size must be between 1 and 500.")


def _validate_lease_seconds(lease_seconds: int) -> None:
    if (
            not isinstance(lease_seconds, int)
            or isinstance(lease_seconds, bool)
            or not 5 <= lease_seconds <= 3600
    ):
        raise ValueError("lease_seconds must be between 5 and 3600.")


def _claim_rows(
        model: type,
        *,
        batch_size: int,
        lease_seconds: int,
        pending_status: str,
        retry_status: str,
        processing_status: str,
) -> list[tuple[Any, str]]:
    """
    Claim eligible queue rows using row-level locks.

    This requires a database that supports SELECT FOR UPDATE SKIP LOCKED,
    such as PostgreSQL. SQLite is not suitable for production queue
    concurrency.
    """

    _validate_batch_size(batch_size)
    _validate_lease_seconds(lease_seconds)

    now = _now()

    eligible = or_(
        (
                model.status.in_([pending_status, retry_status])
                & (
                        model.next_attempt_at.is_(None)
                        | (model.next_attempt_at <= now)
                )
        ),
        (
                (model.status == processing_status)
                & (
                        model.lease_expires_at.is_(None)
                        | (model.lease_expires_at <= now)
                )
        ),
    )

    created_column = (
            getattr(model, "created_at", None)
            or getattr(model, "received_at", None)
    )

    if created_column is None:
        raise QueueLeaseError(
            f"{model.__name__} has no queue creation timestamp column."
        )

    statement = (
        select(model)
        .where(eligible)
        .order_by(created_column, model.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    rows = db.session.scalars(statement).all()

    claimed: list[tuple[Any, str]] = []

    for row in rows:
        token = _new_lease_token()

        row.status = processing_status
        row.lease_token = token
        row.lease_expires_at = now + timedelta(seconds=lease_seconds)
        row.attempts += 1
        row.last_attempt_at = now

        claimed.append((row, token))

    db.session.flush()
    return claimed


def claim_outbox_events(
        *,
        batch_size: int = 10,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> list[tuple[OutboxEvent, str]]:
    """Claim pending, retryable or expired outbox events."""

    return _claim_rows(
        OutboxEvent,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        pending_status="pending",
        retry_status="retry",
        processing_status="processing",
    )


def claim_payment_webhooks(
        *,
        batch_size: int = 10,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> list[tuple[PaymentWebhookEvent, str]]:
    """Claim pending, retryable or expired verified webhooks."""

    return _claim_rows(
        PaymentWebhookEvent,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        pending_status="pending",
        retry_status="retry",
        processing_status="processing",
    )


def claim_notifications(
        *,
        batch_size: int = 10,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> list[tuple[Notification, str]]:
    """Claim pending, retryable or expired notifications."""

    return _claim_rows(
        Notification,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        pending_status="pending",
        retry_status="retry",
        processing_status="sending",
    )


def _renew_lease(
        model: type,
        *,
        row_id: int,
        lease_token: str,
        lease_seconds: int,
        expected_status: str,
) -> None:
    _validate_lease_seconds(lease_seconds)

    row = db.session.scalar(
        select(model)
        .where(model.id == row_id)
        .with_for_update()
    )

    if (
            row is None
            or row.status != expected_status
            or row.lease_token != lease_token
            or row.lease_expires_at is None
            or row.lease_expires_at <= _now()
    ):
        raise LeaseLostError("The worker no longer owns this job.")

    row.lease_expires_at = _now() + timedelta(seconds=lease_seconds)
    db.session.flush()


def renew_outbox_lease(
        event_id: int,
        lease_token: str,
        *,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> None:
    _renew_lease(
        OutboxEvent,
        row_id=event_id,
        lease_token=lease_token,
        lease_seconds=lease_seconds,
        expected_status="processing",
    )


def renew_webhook_lease(
        event_id: int,
        lease_token: str,
        *,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> None:
    _renew_lease(
        PaymentWebhookEvent,
        row_id=event_id,
        lease_token=lease_token,
        lease_seconds=lease_seconds,
        expected_status="processing",
    )


def renew_notification_lease(
        notification_id: int,
        lease_token: str,
        *,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> None:
    _renew_lease(
        Notification,
        row_id=notification_id,
        lease_token=lease_token,
        lease_seconds=lease_seconds,
        expected_status="sending",
    )


def _complete(
        model: type,
        *,
        row_id: int,
        lease_token: str,
        expected_status: str,
        completed_status: str,
        processed_field: str,
) -> None:
    row = db.session.scalar(
        select(model)
        .where(model.id == row_id)
        .with_for_update()
    )

    if (
            row is None
            or row.status != expected_status
            or row.lease_token != lease_token
    ):
        raise LeaseLostError("The worker no longer owns this job.")

    setattr(row, "status", completed_status)
    setattr(row, processed_field, _now())

    row.lease_token = None
    row.lease_expires_at = None

    if hasattr(row, "last_error"):
        row.last_error = None
    elif hasattr(row, "processing_error"):
        row.processing_error = None

    db.session.flush()


def complete_outbox_event(
        event_id: int,
        lease_token: str,
) -> None:
    _complete(
        OutboxEvent,
        row_id=event_id,
        lease_token=lease_token,
        expected_status="processing",
        completed_status="sent",
        processed_field="processed_at",
    )


def complete_notification(
        notification_id: int,
        lease_token: str,
) -> None:
    _complete(
        Notification,
        row_id=notification_id,
        lease_token=lease_token,
        expected_status="sending",
        completed_status="sent",
        processed_field="sent_at",
    )


def _retry(
        model: type,
        *,
        row_id: int,
        lease_token: str,
        expected_status: str,
        retry_status: str,
        dead_status: str,
        error: str,
        max_attempts: int,
) -> bool:
    """
    Release a failed job and schedule a retry.

    Returns True when the job will be retried, False when it is dead-lettered.
    """

    if not isinstance(error, str) or not error.strip():
        error = "Unspecified queue processing error."

    row = db.session.scalar(
        select(model)
        .where(model.id == row_id)
        .with_for_update()
    )

    if (
            row is None
            or row.status != expected_status
            or row.lease_token != lease_token
    ):
        raise LeaseLostError("The worker no longer owns this job.")

    if hasattr(row, "last_error"):
        row.last_error = error[:4000]
    elif hasattr(row, "processing_error"):
        row.processing_error = error[:4000]

    row.lease_token = None
    row.lease_expires_at = None

    if row.attempts >= min(row.max_attempts, max_attempts):
        row.status = dead_status
        row.next_attempt_at = None
        db.session.flush()
        return False

    row.status = retry_status
    row.next_attempt_at = _now() + timedelta(
        seconds=_retry_delay(row.attempts)
    )

    db.session.flush()
    return True


def retry_outbox_event(
        event_id: int,
        lease_token: str,
        error: str,
) -> bool:
    return _retry(
        OutboxEvent,
        row_id=event_id,
        lease_token=lease_token,
        expected_status="processing",
        retry_status="retry",
        dead_status="dead_letter",
        error=error,
        max_attempts=12,
    )


def retry_payment_webhook(
        event_id: int,
        lease_token: str,
        error: str,
) -> bool:
    return _retry(
        PaymentWebhookEvent,
        row_id=event_id,
        lease_token=lease_token,
        expected_status="processing",
        retry_status="retry",
        dead_status="dead_letter",
        error=error,
        max_attempts=12,
    )


def retry_notification(
        notification_id: int,
        lease_token: str,
        error: str,
) -> bool:
    return _retry(
        Notification,
        row_id=notification_id,
        lease_token=lease_token,
        expected_status="sending",
        retry_status="retry",
        dead_status="dead_letter",
        error=error,
        max_attempts=8,
    )


def process_payment_webhook_transaction(
        *,
        event_id: int,
        lease_token: str,
        processor,
) -> None:
    """
    Process a webhook and acknowledge it in one database transaction.

    `processor` is a callable that receives the locked PaymentWebhookEvent.
    It must only perform database work. It must not call a payment provider,
    send email, or commit.

    If the processor raises, the caller must roll back. The webhook remains
    unacknowledged and can be retried after the lease expires or is released.
    """

    event = db.session.scalar(
        select(PaymentWebhookEvent)
        .where(PaymentWebhookEvent.id == event_id)
        .with_for_update()
    )

    if (
            event is None
            or event.status != "processing"
            or event.lease_token != lease_token
    ):
        raise LeaseLostError("The worker no longer owns this webhook.")

    if event.signature_verified_at is None:
        raise QueueLeaseError(
            "An unverified webhook cannot be processed."
        )

    processor(event)

    event.status = "processed"
    event.processed_at = _now()
    event.processing_error = None
    event.lease_token = None
    event.lease_expires_at = None

    db.session.flush()
