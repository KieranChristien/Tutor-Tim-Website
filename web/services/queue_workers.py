from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from web import db
from web.models.notification import Notification
from web.models.outbox import OutboxEvent
from web.models.payment import PaymentWebhookEvent
from web.services.queue_leases import (
    claim_notifications,
    claim_outbox_events,
    claim_payment_webhooks,
    complete_notification,
    complete_outbox_event,
    process_payment_webhook_transaction,
    retry_notification,
    retry_outbox_event,
    retry_payment_webhook,
)

logger = logging.getLogger(__name__)

OutboxHandler = Callable[[OutboxEvent], None]
WebhookHandler = Callable[[PaymentWebhookEvent], None]
NotificationHandler = Callable[[Notification], str | None]


def _error_message(exc: Exception) -> str:
    return (str(exc).strip() or exc.__class__.__name__)[:4000]


def run_outbox_batch(
        handlers: Mapping[str, OutboxHandler],
        *,
        worker_id: str,
        batch_size: int = 10,
) -> dict[str, int]:
    counts = {
        "claimed": 0,
        "processed": 0,
        "retried": 0,
        "dead_lettered": 0,
        "failed": 0,
    }

    try:
        claimed = claim_outbox_events(
            worker_id=worker_id,
            batch_size=batch_size,
        )
        counts["claimed"] = len(claimed)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Could not claim outbox events.")
        counts["failed"] += 1
        return counts

    for event, token in claimed:
        try:
            handler = handlers.get(event.event_type)

            if handler is None:
                raise LookupError(
                    f"No outbox handler registered for {event.event_type!r}."
                )

            # The handler may perform external I/O. It must be idempotent.
            handler(event)

            complete_outbox_event(event.id, token)
            db.session.commit()
            counts["processed"] += 1

        except Exception as exc:
            db.session.rollback()

            try:
                will_retry = retry_outbox_event(
                    event.id,
                    token,
                    _error_message(exc),
                )
                db.session.commit()

                counts["retried" if will_retry else "dead_lettered"] += 1

            except Exception:
                db.session.rollback()
                counts["failed"] += 1
                logger.exception(
                    "Could not record failure for outbox event %s.",
                    event.id,
                )

            logger.exception("Outbox event %s failed.", event.id)

    return counts


def run_payment_webhook_batch(
        handlers: Mapping[str, WebhookHandler],
        *,
        worker_id: str,
        batch_size: int = 10,
) -> dict[str, int]:
    counts = {
        "claimed": 0,
        "processed": 0,
        "retried": 0,
        "dead_lettered": 0,
        "failed": 0,
    }

    try:
        claimed = claim_payment_webhooks(
            worker_id=worker_id,
            batch_size=batch_size,
        )
        counts["claimed"] = len(claimed)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Could not claim payment webhooks.")
        counts["failed"] += 1
        return counts

    for event, token in claimed:
        try:
            handler = handlers.get(event.event_type)

            if handler is None:
                raise LookupError(
                    f"No webhook handler registered for {event.event_type!r}."
                )

            process_payment_webhook_transaction(
                event_id=event.id,
                lease_token=token,
                processor=handler,
            )

            db.session.commit()
            counts["processed"] += 1

        except Exception as exc:
            db.session.rollback()

            try:
                will_retry = retry_payment_webhook(
                    event.id,
                    token,
                    _error_message(exc),
                )
                db.session.commit()

                counts["retried" if will_retry else "dead_lettered"] += 1

            except Exception:
                db.session.rollback()
                counts["failed"] += 1
                logger.exception(
                    "Could not record failure for webhook %s.",
                    event.id,
                )

            logger.exception("Payment webhook %s failed.", event.id)

    return counts


def run_notification_batch(
        handler: NotificationHandler,
        *,
        worker_id: str,
        batch_size: int = 10,
) -> dict[str, int]:
    counts = {
        "claimed": 0,
        "sent": 0,
        "retried": 0,
        "failed": 0,
    }

    try:
        claimed = claim_notifications(
            worker_id=worker_id,
            batch_size=batch_size,
        )
        counts["claimed"] = len(claimed)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Could not claim notifications.")
        counts["failed"] += 1
        return counts

    for notification, token in claimed:
        try:
            # Return the provider's message ID when available.
            provider_message_id = handler(notification)

            complete_notification(
                notification.id,
                token,
                provider_message_id=provider_message_id,
            )

            db.session.commit()
            counts["sent"] += 1

        except Exception as exc:
            db.session.rollback()

            try:
                will_retry = retry_notification(
                    notification.id,
                    token,
                    _error_message(exc),
                )
                db.session.commit()

                if will_retry:
                    counts["retried"] += 1
                else:
                    # Notification terminal state is FAILED, not DEAD_LETTER.
                    counts["failed"] += 1

            except Exception:
                db.session.rollback()
                counts["failed"] += 1
                logger.exception(
                    "Could not record failure for notification %s.",
                    notification.id,
                )

            logger.exception("Notification %s failed.", notification.id)

    return counts
