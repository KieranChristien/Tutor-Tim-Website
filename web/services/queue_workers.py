from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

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
NotificationHandler = Callable[[Notification], None]


def _safe_error_message(exc: Exception) -> str:
    """
    Return an error string suitable for queue metadata.

    Do not include credentials, payment secrets or full webhook headers in
    exception messages. Provider adapters should sanitise their exceptions.
    """

    message = str(exc).strip() or exc.__class__.__name__
    return message[:4000]


def run_outbox_batch(
        handlers: Mapping[str, OutboxHandler],
        *,
        batch_size: int = 10,
) -> dict[str, int]:
    """
    Claim and deliver a batch of outbox events.

    Handlers may perform external I/O. They must be idempotent because
    delivery is at-least-once.

    Each event is claimed and committed before its handler runs.
    """

    counts = {
        "claimed": 0,
        "sent": 0,
        "retried": 0,
        "dead_lettered": 0,
        "failed": 0,
    }

    try:
        claimed = claim_outbox_events(batch_size=batch_size)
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

            # External delivery happens outside the claim transaction.
            handler(event)

            complete_outbox_event(event.id, token)
            db.session.commit()
            counts["sent"] += 1

        except Exception as exc:
            db.session.rollback()
            error = _safe_error_message(exc)

            try:
                will_retry = retry_outbox_event(
                    event.id,
                    token,
                    error,
                )
                db.session.commit()

                if will_retry:
                    counts["retried"] += 1
                else:
                    counts["dead_lettered"] += 1

            except Exception:
                db.session.rollback()
                counts["failed"] += 1
                logger.exception(
                    "Could not record outbox failure for event %s.",
                    event.id,
                )

            logger.exception(
                "Outbox event %s failed.",
                event.id,
            )

    return counts


def run_payment_webhook_batch(
        handlers: Mapping[str, WebhookHandler],
        *,
        batch_size: int = 10,
) -> dict[str, int]:
    """
    Claim and process a batch of verified payment webhooks.

    The handler must perform database-only work. The webhook's state change,
    credit-ledger operation and acknowledgement are committed together.
    """

    counts = {
        "claimed": 0,
        "processed": 0,
        "retried": 0,
        "dead_lettered": 0,
        "failed": 0,
    }

    try:
        claimed = claim_payment_webhooks(batch_size=batch_size)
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

            # The processor and webhook acknowledgement share one
            # transaction. If processing fails, neither is committed.
            process_payment_webhook_transaction(
                event_id=event.id,
                lease_token=token,
                processor=handler,
            )

            db.session.commit()
            counts["processed"] += 1

        except Exception as exc:
            db.session.rollback()
            error = _safe_error_message(exc)

            try:
                will_retry = retry_payment_webhook(
                    event.id,
                    token,
                    error,
                )
                db.session.commit()

                if will_retry:
                    counts["retried"] += 1
                else:
                    counts["dead_lettered"] += 1

            except Exception:
                db.session.rollback()
                counts["failed"] += 1
                logger.exception(
                    "Could not record webhook failure for event %s.",
                    event.id,
                )

            logger.exception(
                "Payment webhook %s failed.",
                event.id,
            )

    return counts


def run_notification_batch(
        handler: NotificationHandler,
        *,
        batch_size: int = 10,
) -> dict[str, int]:
    """
    Claim and send a batch of notifications.

    The handler is responsible for sending the notification through the
    configured email/SMS provider. It must be safe to retry.
    """

    counts = {
        "claimed": 0,
        "sent": 0,
        "retried": 0,
        "dead_lettered": 0,
        "failed": 0,
    }

    try:
        claimed = claim_notifications(batch_size=batch_size)
        counts["claimed"] = len(claimed)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Could not claim notifications.")
        counts["failed"] += 1
        return counts

    for notification, token in claimed:
        try:
            # External delivery occurs after the claim has been committed.
            handler(notification)

            complete_notification(notification.id, token)
            db.session.commit()
            counts["sent"] += 1

        except Exception as exc:
            db.session.rollback()
            error = _safe_error_message(exc)

            try:
                will_retry = retry_notification(
                    notification.id,
                    token,
                    error,
                )
                db.session.commit()

                if will_retry:
                    counts["retried"] += 1
                else:
                    counts["dead_lettered"] += 1

            except Exception:
                db.session.rollback()
                counts["failed"] += 1
                logger.exception(
                    "Could not record notification failure for %s.",
                    notification.id,
                )

            logger.exception(
                "Notification %s failed.",
                notification.id,
            )

    return counts
