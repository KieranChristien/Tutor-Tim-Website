from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, or_, select, update

from web import db
from web.models.notification import Notification, NotificationStatus, NotificationChannel
from web.models.outbox import OutboxEvent, OutboxStatus
from web.models.payment import PaymentWebhookEvent, PaymentWebhookStatus

DEFAULT_LEASE_SECONDS = 60
DEFAULT_BASE_RETRY_SECONDS = 5
DEFAULT_MAX_RETRY_SECONDS = 3600


class QueueLeaseError(Exception):
    """Base exception for queue lease operations."""


class LeaseLostError(QueueLeaseError):
    """Raised when a worker no longer owns a queue item."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _retry_delay(
        attempts: int,
        *,
        base_seconds: int = DEFAULT_BASE_RETRY_SECONDS,
        max_seconds: int = DEFAULT_MAX_RETRY_SECONDS,
) -> int:
    exponent = max(0, attempts - 1)
    delay = min(max_seconds, base_seconds * (2 ** exponent))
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
        worker_id: str,
        pending_status: Any,
        processing_status: Any,
        terminal_status: Any,
        schedule_field: str,
        creation_field: str,
        not_before_field: str | None = None,
        terminal_timestamp_field: str | None,
        additional_filter: Any | None = None,
) -> list[tuple[Any, str]]:
    """
    Claim ready items and reclaim expired leases.

    Rows at their attempt limit are moved to their terminal state rather
    than being claimed again.

    Requires PostgreSQL (or another database supporting FOR UPDATE
    SKIP LOCKED) for safe concurrent workers.
    """

    _validate_batch_size(batch_size)
    _validate_lease_seconds(lease_seconds)

    if not isinstance(worker_id, str) or not worker_id.strip():
        raise ValueError("worker_id must be a non-empty string.")

    if len(worker_id) > 100:
        raise ValueError("worker_id cannot exceed 100 characters.")

    now = _now()
    schedule_column = getattr(model, schedule_field)
    creation_column = getattr(model, creation_field)
    not_before_column = (
        getattr(model, not_before_field)
        if not_before_field is not None
        else None
    )

    ready_pending = and_(
        model.status == pending_status,
        or_(
            schedule_column.is_(None),
            schedule_column <= now,
        ),
        *(
            [
                or_(
                    not_before_column.is_(None),
                    not_before_column <= now,
                )
            ]
            if not_before_column is not None
            else []
        ),
    )

    expired_processing = and_(
        model.status == processing_status,
        or_(
            model.lease_expires_at.is_(None),
            model.lease_expires_at <= now,
        ),
    )

    statement = (
        select(model)
        .where(or_(ready_pending, expired_processing))
    )

    if additional_filter is not None:
        statement = statement.where(additional_filter)

    statement = (
        statement
        .order_by(creation_column, model.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    rows = list(db.session.scalars(statement).all())
    claimed: list[tuple[Any, str]] = []

    for row in rows:
        # A worker may have crashed on its final permitted attempt.
        if row.attempts >= row.max_attempts:
            row.status = terminal_status
            row.lease_owner = None
            row.lease_token = None
            row.lease_expires_at = None

            if terminal_timestamp_field is not None:
                setattr(row, terminal_timestamp_field, now)

            continue

        token = str(uuid.uuid4())

        row.status = processing_status
        row.lease_owner = worker_id
        row.lease_token = token
        row.lease_expires_at = now + timedelta(seconds=lease_seconds)
        row.attempts += 1
        row.last_attempt_at = now

        claimed.append((row, token))

    db.session.flush()
    return claimed


def claim_outbox_events(
        *,
        worker_id: str,
        batch_size: int = 10,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> list[tuple[OutboxEvent, str]]:
    return _claim_rows(
        OutboxEvent,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        worker_id=worker_id,
        pending_status=OutboxStatus.PENDING,
        processing_status=OutboxStatus.PROCESSING,
        terminal_status=OutboxStatus.DEAD_LETTER,
        schedule_field="available_at",
        creation_field="created_at",
        terminal_timestamp_field="dead_lettered_at",
    )


def claim_payment_webhooks(
        *,
        worker_id: str,
        batch_size: int = 10,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> list[tuple[PaymentWebhookEvent, str]]:
    return _claim_rows(
        PaymentWebhookEvent,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        worker_id=worker_id,
        pending_status=PaymentWebhookStatus.PENDING,
        processing_status=PaymentWebhookStatus.PROCESSING,
        terminal_status=PaymentWebhookStatus.DEAD_LETTER,
        schedule_field="available_at",
        creation_field="received_at",
        terminal_timestamp_field="dead_lettered_at",
    )


def claim_notifications(
        *,
        worker_id: str,
        batch_size: int = 10,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
        channel: NotificationChannel | None = None,
        template_keys: tuple[str, ...] | None = None,
) -> list[tuple[Notification, str]]:
    filters = []

    if channel is not None:
        filters.append(
            Notification.channel == channel
        )

    if template_keys is not None:

        # An empty tuple must match nothing, not everything.
        if not template_keys:
            return []

        filters.append(
            Notification.template_key.in_(template_keys)
        )

    additional_filter = (
        and_(*filters)
        if filters
        else None
    )

    return _claim_rows(
        Notification,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        worker_id=worker_id,
        pending_status=NotificationStatus.PENDING,
        processing_status=NotificationStatus.SENDING,
        terminal_status=NotificationStatus.FAILED,
        schedule_field="available_at",
        not_before_field="scheduled_at",
        creation_field="created_at",
        terminal_timestamp_field=None,
        additional_filter=additional_filter,
    )


def _get_owned_row(
        model: type,
        *,
        row_id: int,
        lease_token: str,
        expected_status: Any,
) -> Any:
    row = db.session.scalar(
        select(model)
        .where(model.id == row_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if (
            row is None
            or row.status != expected_status
            or row.lease_token != lease_token
            or row.lease_expires_at is None
            or row.lease_expires_at <= _now()
    ):
        raise LeaseLostError("The worker no longer owns this queue item.")

    return row


def _renew_lease(
        model: type,
        *,
        row_id: int,
        lease_token: str,
        lease_seconds: int,
        expected_status: Any,
) -> None:
    _validate_lease_seconds(lease_seconds)

    row = _get_owned_row(
        model,
        row_id=row_id,
        lease_token=lease_token,
        expected_status=expected_status,
    )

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
        expected_status=OutboxStatus.PROCESSING,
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
        expected_status=PaymentWebhookStatus.PROCESSING,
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
        expected_status=NotificationStatus.SENDING,
    )


def _clear_lease(row: Any) -> None:
    row.lease_owner = None
    row.lease_token = None
    row.lease_expires_at = None


def complete_outbox_event(
        event_id: int,
        lease_token: str,
) -> None:
    row = _get_owned_row(
        OutboxEvent,
        row_id=event_id,
        lease_token=lease_token,
        expected_status=OutboxStatus.PROCESSING,
    )

    row.status = OutboxStatus.PROCESSED
    row.processed_at = _now()
    row.last_error = None
    _clear_lease(row)

    db.session.flush()


def complete_notification(
        notification_id: int,
        lease_token: str,
        *,
        provider_message_id: str | None = None,
) -> None:
    row = _get_owned_row(
        Notification,
        row_id=notification_id,
        lease_token=lease_token,
        expected_status=NotificationStatus.SENDING,
    )

    row.status = NotificationStatus.SENT
    row.sent_at = _now()
    row.last_error = None
    row.provider_message_id = provider_message_id
    _clear_lease(row)

    db.session.flush()


def _retry(
        model: type,
        *,
        row_id: int,
        lease_token: str,
        expected_status: Any,
        pending_status: Any,
        terminal_status: Any,
        schedule_field: str,
        error: str,
        terminal_timestamp_field: str | None,
) -> bool:
    """
    Release a failed item.

    Returns True if it was scheduled for retry, False if it became terminal.
    """

    if not isinstance(error, str) or not error.strip():
        error = "Unspecified queue processing error."

    row = _get_owned_row(
        model,
        row_id=row_id,
        lease_token=lease_token,
        expected_status=expected_status,
    )

    row.last_error = error[:4000]
    _clear_lease(row)

    if row.attempts >= row.max_attempts:
        row.status = terminal_status

        if terminal_timestamp_field is not None:
            setattr(row, terminal_timestamp_field, _now())

        db.session.flush()
        return False

    row.status = pending_status
    setattr(
        row,
        schedule_field,
        _now() + timedelta(seconds=_retry_delay(row.attempts)),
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
        expected_status=OutboxStatus.PROCESSING,
        pending_status=OutboxStatus.PENDING,
        terminal_status=OutboxStatus.DEAD_LETTER,
        schedule_field="available_at",
        error=error,
        terminal_timestamp_field="dead_lettered_at",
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
        expected_status=PaymentWebhookStatus.PROCESSING,
        pending_status=PaymentWebhookStatus.PENDING,
        terminal_status=PaymentWebhookStatus.DEAD_LETTER,
        schedule_field="available_at",
        error=error,
        terminal_timestamp_field="dead_lettered_at",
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
        expected_status=NotificationStatus.SENDING,
        pending_status=NotificationStatus.PENDING,
        terminal_status=NotificationStatus.FAILED,
        schedule_field="available_at",
        error=error,
        terminal_timestamp_field=None,
    )


def load_payment_webhook_for_processing(
        *,
        event_id: int,
        lease_token: str,
) -> PaymentWebhookEvent:
    """
    Load a webhook without locking its row for the duration of processing.

    The worker's heartbeat must be able to update lease_expires_at while
    the webhook handler is running.
    """

    event = db.session.scalar(
        select(PaymentWebhookEvent)
        .where(PaymentWebhookEvent.id == event_id)
        .execution_options(populate_existing=True)
    )

    if (
            event is None
            or event.status != PaymentWebhookStatus.PROCESSING
            or event.lease_token != lease_token
            or event.lease_expires_at is None
            or event.lease_expires_at <= _now()
    ):
        raise LeaseLostError(
            "The worker no longer owns this payment webhook."
        )

    if event.signature_verified_at is None:
        raise QueueLeaseError(
            "An unverified webhook cannot be processed."
        )

    return event


def complete_payment_webhook(
        event_id: int,
        lease_token: str,
) -> None:
    """
    Acknowledge a webhook only if the worker still owns a live lease.

    This is a conditional UPDATE rather than a previously acquired
    row lock, allowing lease renewal during the handler.
    """

    completed_at = _now()

    statement = (
        update(PaymentWebhookEvent)
        .where(
            PaymentWebhookEvent.id == event_id,
            PaymentWebhookEvent.status == PaymentWebhookStatus.PROCESSING,
            PaymentWebhookEvent.lease_token == lease_token,
            PaymentWebhookEvent.lease_expires_at > completed_at,
        )
        .values(
            status=PaymentWebhookStatus.PROCESSED,
            processed_at=completed_at,
            last_error=None,
            lease_owner=None,
            lease_token=None,
            lease_expires_at=None,
        )
        .execution_options(synchronize_session="fetch")
    )

    result = db.session.execute(statement)

    if result.rowcount != 1:
        raise LeaseLostError(
            "The webhook lease expired or was claimed by another worker."
        )

    db.session.flush()
