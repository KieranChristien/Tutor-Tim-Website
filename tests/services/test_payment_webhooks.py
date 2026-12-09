import hashlib

import pytest
from sqlalchemy import func, select

from web import db
from web.models.payment import PaymentProvider, PaymentWebhookEvent, PaymentWebhookStatus
from web.services.payment_webhooks import (
    VerifiedWebhook,
    WebhookConflictError,
    persist_verified_webhook,
)


def make_verified(
        *,
        provider=PaymentProvider.PAYFAST,
        event_id="evt-1",
        event_type="payment.success",
        raw_body=b'{"id":"evt-1"}',
        payload=None
):
    return VerifiedWebhook(
        provider=provider,
        provider_event_id=event_id,
        event_type=event_type,
        raw_body=raw_body,
        payload=payload if payload is not None else {"id": event_id},
    )


def test_persist_verified_webhook_stores_hash_and_pending_state():
    raw = b'{"event":"payment.success","id":"evt-1"}'
    event, created = persist_verified_webhook(
        make_verified(raw_body=raw, payload={"event": "payment.success", "id": "evt-1"})
    )
    assert created is True
    assert event.status == PaymentWebhookStatus.PENDING
    assert event.signature_verified_at is not None
    assert event.payload_hash == hashlib.sha256(raw).hexdigest()
    assert event.attempts == 0


def test_duplicate_identical_webhook_returns_existing_event():
    verified = make_verified()
    first, created_first = persist_verified_webhook(verified)
    second, created_second = persist_verified_webhook(verified)
    assert created_first is True
    assert created_second is False
    assert first.id == second.id
    assert db.session.scalar(select(func.count()).select_from(PaymentWebhookEvent)) == 1


def test_reused_provider_event_id_with_different_raw_body_conflicts():
    persist_verified_webhook(make_verified(raw_body=b'{"amount":10}'))
    with pytest.raises(WebhookConflictError):
        persist_verified_webhook(make_verified(raw_body=b'{"amount":100}'))


def test_same_event_id_from_different_providers_is_distinct():
    paypal, _ = persist_verified_webhook(
        make_verified(provider=PaymentProvider.PAYPAL, raw_body=b'{"id":1}')
    )
    payfast, created = persist_verified_webhook(
        make_verified(provider=PaymentProvider.PAYFAST, raw_body=b'{"id":1}')
    )
    assert created is True
    assert paypal.id != payfast.id


@pytest.mark.parametrize(
    "verified",
    [
        make_verified(event_id=""),
        make_verified(event_id="x" * 256),
        make_verified(event_type=""),
        make_verified(event_type="x" * 101),
        make_verified(raw_body=b""),
        VerifiedWebhook(
            provider=PaymentProvider.PAYFAST,
            provider_event_id="evt",
            event_type="payment.success",
            raw_body=b"raw",
            payload=[],
        ),
        make_verified(provider="unsupported"),
    ],
)
def test_invalid_webhook_input_is_rejected(verified):
    with pytest.raises(ValueError):
        persist_verified_webhook(verified)
