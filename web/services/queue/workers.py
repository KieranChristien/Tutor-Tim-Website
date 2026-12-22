from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from threading import Event, Thread
from typing import Any, TypeVar

from flask import current_app

from web import db
from web.models.notification import Notification, NotificationChannel
from web.models.outbox import OutboxEvent
from web.models.payment import PaymentWebhookEvent
from web.services.queue.leases import (
    DEFAULT_LEASE_SECONDS,
    LeaseLostError,
    claim_notifications,
    claim_outbox_events,
    claim_payment_webhooks,
    complete_notification,
    complete_outbox_event,
    complete_payment_webhook,
    load_payment_webhook_for_processing,
    renew_notification_lease,
    renew_outbox_lease,
    renew_webhook_lease,
    retry_notification,
    retry_outbox_event,
    retry_payment_webhook,
)

logger = logging.getLogger(__name__)

OutboxHandler = Callable[[OutboxEvent], None]
WebhookHandler = Callable[[PaymentWebhookEvent], None]
NotificationHandler = Callable[[Notification], str | None]

QueueItem = TypeVar("QueueItem")


def _error_message(exc: Exception) -> str:
    return (str(exc).strip() or exc.__class__.__name__)[:4000]


def _validate_batch_size(batch_size: int) -> None:
    if (
            not isinstance(batch_size, int)
            or isinstance(batch_size, bool)
            or not 1 <= batch_size <= 500
    ):
        raise ValueError("batch_size must be between 1 and 500.")


def _heartbeat_interval_seconds(lease_seconds: int) -> float:
    """
    Renew approximately three times per lease period.

    The minimum interval is one second.
    """

    return max(1.0, lease_seconds / 3.0)


def _call_with_lease_heartbeat(
    operation: Callable[[], Any],
    *,
    renew: Callable[[], None],
    lease_seconds: int,
    description: str,
) -> Any:
    """
    Execute an operation while a background thread renews its lease.

    The heartbeat thread gets its own Flask app context and SQLAlchemy
    session. Do not pass ORM objects from the worker thread into it:
    the renew callback should use only the row ID and lease token.
    """

    app = current_app._get_current_object()

    stop_event = Event()
    heartbeat_errors: list[Exception] = []

    interval = _heartbeat_interval_seconds(lease_seconds)

    def heartbeat_loop() -> None:
        while not stop_event.wait(interval):
            try:
                with app.app_context():
                    try:
                        renew()
                        db.session.commit()
                    except Exception:
                        db.session.rollback()
                        raise

            except Exception as exc:
                heartbeat_errors.append(exc)

                logger.exception(
                    "Lease heartbeat failed for %s.",
                    description,
                )

                return

    heartbeat_thread = Thread(
        target=heartbeat_loop,
        name=f"lease-heartbeat-{description}",
        daemon=True,
    )

    heartbeat_thread.start()

    try:
        result = operation()

    finally:
        # Stop and join before completing or retrying the queue item.
        # This prevents the heartbeat racing with the acknowledgement.
        stop_event.set()
        heartbeat_thread.join()

    if heartbeat_errors:
        raise LeaseLostError(
            f"The lease heartbeat failed for {description}.",
        ) from heartbeat_errors[0]

    return result


def _run_batch(
    *,
    queue_name: str,
    worker_id: str,
    batch_size: int,
    lease_seconds: int,
    claim_one: Callable[[], list[tuple[QueueItem, str]]],
    process_one: Callable[[QueueItem, str], Any],
    renew_one: Callable[[int, str], None],
    complete_one: Callable[[int, str, Any], None],
    retry_one: Callable[[int, str, str], bool],
    processed_key: str,
    terminal_key: str,
) -> dict[str, int]:
    """
    Shared worker loop.

    Exactly one item is claimed at a time. Its lease is renewed while
    its handler runs, then it is completed or scheduled for retry.
    """

    _validate_batch_size(batch_size)

    counts = {
        "claimed": 0,
        processed_key: 0,
        "retried": 0,
        terminal_key: 0,
        "failed": 0,
    }

    for _ in range(batch_size):
        # ----------------------------------------------------------
        # Claim exactly one item.
        # ----------------------------------------------------------

        try:
            claimed = claim_one()
            db.session.commit()

        except Exception:
            db.session.rollback()

            logger.exception(
                "Could not claim queue item. queue_name=%s worker_id=%s",
                queue_name,
                worker_id,
            )

            counts["failed"] += 1
            break

        if not claimed:
            break

        item, token = claimed[0]
        item_id = item.id

        counts["claimed"] += 1

        # ----------------------------------------------------------
        # Process the item with an active heartbeat.
        # ----------------------------------------------------------

        try:
            result = _call_with_lease_heartbeat(
                lambda: process_one(item, token),
                renew=lambda: renew_one(item_id, token),
                lease_seconds=lease_seconds,
                description=f"{queue_name}-{item_id}-worker-{worker_id}",
            )

            # The heartbeat has stopped and joined before this runs.
            complete_one(item_id, token, result)

            db.session.commit()
            counts[processed_key] += 1

        except Exception as processing_error:
            db.session.rollback()

            retry_scheduled: bool | None = None

            try:
                will_retry = retry_one(
                    item_id,
                    token,
                    _error_message(processing_error),
                )

                db.session.commit()

            except Exception:
                db.session.rollback()
                counts["failed"] += 1

                logger.exception(
                    "Could not record queue item failure. "
                    "queue_name=%s worker_id=%s item_id=%s",
                    queue_name,
                    worker_id,
                    item_id,
                )

            else:
                retry_scheduled = will_retry

                if will_retry:
                    counts["retried"] += 1
                else:
                    counts[terminal_key] += 1

            log_method = (
                logger.warning
                if retry_scheduled is True
                else logger.error
            )

            log_method(
                "Queue item processing failed. queue_name=%s "
                "worker_id=%s item_id=%s retry_scheduled=%s",
                queue_name,
                worker_id,
                item_id,
                retry_scheduled,
                exc_info=(
                    type(processing_error),
                    processing_error,
                    processing_error.__traceback__,
                ),
            )

    return counts


def run_outbox_batch(
    handlers: Mapping[str, OutboxHandler],
    *,
    worker_id: str,
    batch_size: int = 10,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> dict[str, int]:
    def process(event: OutboxEvent, token: str) -> None:
        handler = handlers.get(event.event_type)

        if handler is None:
            raise LookupError(
                f"No outbox handler registered for {event.event_type!r}.",
            )

        handler(event)

    return _run_batch(
        queue_name="outbox",
        worker_id=worker_id,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        claim_one=lambda: claim_outbox_events(
            worker_id=worker_id,
            batch_size=1,
            lease_seconds=lease_seconds,
        ),
        process_one=process,
        renew_one=lambda item_id, token: renew_outbox_lease(
            item_id,
            token,
            lease_seconds=lease_seconds,
        ),
        complete_one=lambda item_id, token, result: complete_outbox_event(
            item_id,
            token,
        ),
        retry_one=retry_outbox_event,
        processed_key="processed",
        terminal_key="dead_lettered",
    )


def run_payment_webhook_batch(
    handlers: Mapping[str, WebhookHandler],
    *,
    worker_id: str,
    batch_size: int = 10,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> dict[str, int]:
    def process(event: PaymentWebhookEvent, token: str) -> None:
        # This query deliberately does not use FOR UPDATE. The heartbeat
        # needs to update the webhook row while the handler runs.
        current_event = load_payment_webhook_for_processing(
            event_id=event.id,
            lease_token=token,
        )

        handler = handlers.get(current_event.event_type)

        if handler is None:
            raise LookupError(
                f"No webhook handler registered for "
                f"{current_event.event_type!r}.",
            )

        handler(current_event)

    return _run_batch(
        queue_name="payment-webhook",
        worker_id=worker_id,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        claim_one=lambda: claim_payment_webhooks(
            worker_id=worker_id,
            batch_size=1,
            lease_seconds=lease_seconds,
        ),
        process_one=process,
        renew_one=lambda item_id, token: renew_webhook_lease(
            item_id,
            token,
            lease_seconds=lease_seconds,
        ),
        complete_one=lambda item_id, token, result: complete_payment_webhook(
            item_id,
            token,
        ),
        retry_one=retry_payment_webhook,
        processed_key="processed",
        terminal_key="dead_lettered",
    )


def run_notification_batch(
    handler: NotificationHandler,
    *,
    worker_id: str,
    batch_size: int = 10,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    channel: NotificationChannel | None = None,
    template_keys: tuple[str, ...] | None = None,
) -> dict[str, int]:
    def process(notification: Notification, token: str) -> str | None:
        return handler(notification)

    def complete(
        item_id: int,
        token: str,
        provider_message_id: str | None,
    ) -> None:
        complete_notification(
            item_id,
            token,
            provider_message_id=provider_message_id,
        )

    return _run_batch(
        queue_name="notification",
        worker_id=worker_id,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        claim_one=lambda: claim_notifications(
            worker_id=worker_id,
            batch_size=1,
            lease_seconds=lease_seconds,
            channel=channel,
            template_keys=template_keys,
        ),
        process_one=process,
        renew_one=lambda item_id, token: renew_notification_lease(
            item_id,
            token,
            lease_seconds=lease_seconds,
        ),
        complete_one=complete,
        retry_one=retry_notification,
        processed_key="sent",
        terminal_key="failed",
    )
