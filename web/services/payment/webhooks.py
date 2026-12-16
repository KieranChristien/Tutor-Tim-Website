from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import select

from web import db
from web.models.payment import (
    PaymentProvider,
    PaymentWebhookEvent,
    PaymentWebhookStatus,
)
from web.services.database import flush_session


class VerifiedWebhook:
    """Marker object created only by a successful provider verification step."""

    def __init__(
        self,
        *,
        provider: PaymentProvider,
        provider_event_id: str,
        event_type: str,
        raw_body: bytes,
        payload: dict,
    ) -> None:
        self.provider = provider
        self.provider_event_id = provider_event_id
        self.event_type = event_type
        self.raw_body = raw_body
        self.payload = payload


class WebhookError(Exception):
    """Base exception for payment webhook operations."""


class WebhookNotVerifiedError(WebhookError):
    """Raised when an unauthenticated webhook is submitted for persistence."""


class WebhookConflictError(WebhookError):
    """Raised when a provider event ID is reused with different content."""


def persist_verified_webhook(
    verified: VerifiedWebhook,
) -> tuple[PaymentWebhookEvent, bool]:
    """
    Persist a webhook after its provider signature has been verified.

    The provider adapter must perform signature verification before calling
    this function. This function deliberately does not implement PayPal,
    Paystack or PayFast signature verification.

    Returns:
        (event, created)

    `created` is False when an identical provider event was already stored.

    The caller owns the transaction. This function never commits.
    """
    provider = verified.provider
    provider_event_id = verified.provider_event_id
    event_type = verified.event_type
    raw_body = verified.raw_body
    payload = verified.payload

    try:
        provider = PaymentProvider(provider)
    except (TypeError, ValueError) as exc:
        raise ValueError("Unsupported payment provider.") from exc

    if (
            not isinstance(provider_event_id, str)
            or not provider_event_id.strip()
            or len(provider_event_id) > 255
    ):
        raise ValueError("A valid provider event ID is required.")

    if (
            not isinstance(event_type, str)
            or not event_type.strip()
            or len(event_type) > 100
    ):
        raise ValueError("A valid webhook event type is required.")

    if not isinstance(raw_body, bytes) or not raw_body:
        raise ValueError("The original raw webhook body is required.")

    if not isinstance(payload, dict):
        raise ValueError("The parsed webhook payload must be a dictionary.")

    payload_hash = hashlib.sha256(raw_body).hexdigest()

    existing = db.session.scalar(
        select(PaymentWebhookEvent)
        .where(
            PaymentWebhookEvent.provider == provider,
            PaymentWebhookEvent.provider_event_id == provider_event_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True),
    )

    if existing is not None:
        if (
                existing.payload_hash != payload_hash
                or existing.event_type != event_type
        ):
            raise WebhookConflictError(
                "The provider reused an event ID with different content.",
            )

        return existing, False

    event = PaymentWebhookEvent(
        provider=provider,
        provider_event_id=provider_event_id,
        event_type=event_type,
        payload=payload,
        payload_hash=payload_hash,
        signature_verified_at=datetime.now(timezone.utc),
        status=PaymentWebhookStatus.PENDING,
        attempts=0,
        max_attempts=12,
    )

    db.session.add(event)

    if not flush_session(
            error_message=None,
            debug_message="Failed to persist verified payment webhook.",
            rollback_on_error=False,
    ):
        raise WebhookError(
            "Unable to persist the verified payment webhook.",
        )

    return event, True
