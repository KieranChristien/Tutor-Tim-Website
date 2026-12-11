from datetime import datetime, timedelta, timezone

import pytest

from web import db
from web.models.notification import NotificationStatus
from web.models.outbox import OutboxStatus
from web.models.payment import PaymentWebhookStatus
from web.services.payment_webhooks import VerifiedWebhook, persist_verified_webhook
from web.services import queue_leases as leases


def _advance_past_lease(monkeypatch, event) -> None:
    """Advance the queue clock beyond the current lease expiry."""

    assert event.lease_expires_at is not None

    expired_at = event.lease_expires_at + timedelta(seconds=1)

    monkeypatch.setattr(
        leases,
        "_now",
        lambda: expired_at,
    )


def _webhook():
    return persist_verified_webhook(
        VerifiedWebhook(
            provider="payfast",
            provider_event_id="lease-event-1",
            event_type="payment.success",
            raw_body=b'{"id":"lease-event-1"}',
            payload={"id": "lease-event-1"},
        ),
    )[0]


def test_claim_outbox_sets_worker_token_expiry_and_attempt(outbox_factory):
    event = outbox_factory()
    claimed = leases.claim_outbox_events(
        worker_id="worker-a",
        batch_size=1,
        lease_seconds=30,
    )
    assert len(claimed) == 1
    claimed_event, token = claimed[0]
    assert claimed_event.id == event.id
    assert claimed_event.status == OutboxStatus.PROCESSING
    assert claimed_event.lease_owner == "worker-a"
    assert claimed_event.lease_token == token
    assert claimed_event.lease_expires_at > datetime.now(timezone.utc)
    assert claimed_event.attempts == 1
    assert claimed_event.last_attempt_at is not None


def test_claim_does_not_claim_future_available_outbox_event(outbox_factory):
    event = outbox_factory()
    event.available_at = datetime.now(timezone.utc) + timedelta(hours=1)
    db.session.flush()
    assert leases.claim_outbox_events(worker_id="worker-a") == []


def test_expired_outbox_lease_is_reclaimed_with_new_token(
    outbox_factory,
    monkeypatch,
):
    event = outbox_factory()

    first = leases.claim_outbox_events(
        worker_id="worker-a",
        batch_size=1,
    )[0][1]

    _advance_past_lease(monkeypatch, event)

    second_item, second = leases.claim_outbox_events(
        worker_id="worker-b",
        batch_size=1,
    )[0]

    assert second_item.id == event.id
    assert second != first
    assert second_item.lease_owner == "worker-b"
    assert second_item.attempts == 2

    with pytest.raises(leases.LeaseLostError):
        leases.complete_outbox_event(event.id, first)


def test_final_expired_attempt_is_dead_lettered(
    outbox_factory,
    monkeypatch,
):
    event = outbox_factory(max_attempts=1)

    leases.claim_outbox_events(
        worker_id="worker-a",
        batch_size=1,
    )

    _advance_past_lease(monkeypatch, event)

    assert leases.claim_outbox_events(
        worker_id="worker-b",
        batch_size=1,
    ) == []

    assert event.status == OutboxStatus.DEAD_LETTER
    assert event.dead_lettered_at is not None
    assert event.lease_token is None


def test_renew_extends_outbox_lease(outbox_factory):
    event = outbox_factory()
    _, token = leases.claim_outbox_events(
        worker_id="worker-a",
        batch_size=1,
        lease_seconds=10,
    )[0]
    original_expiry = event.lease_expires_at
    leases.renew_outbox_lease(event.id, token, lease_seconds=30)
    assert event.lease_expires_at > original_expiry


def test_renew_rejects_wrong_token(outbox_factory):
    event = outbox_factory()
    leases.claim_outbox_events(worker_id="worker-a", batch_size=1)
    with pytest.raises(leases.LeaseLostError):
        leases.renew_outbox_lease(event.id, "wrong-token")


def test_renew_rejects_expired_lease(
    outbox_factory,
    monkeypatch,
):
    event = outbox_factory()

    _, token = leases.claim_outbox_events(
        worker_id="worker-a",
        batch_size=1,
    )[0]

    _advance_past_lease(monkeypatch, event)

    with pytest.raises(leases.LeaseLostError):
        leases.renew_outbox_lease(event.id, token)


def test_complete_outbox_clears_lease_and_sets_timestamp(outbox_factory):
    event = outbox_factory()
    _, token = leases.claim_outbox_events(worker_id="worker-a", batch_size=1)[0]
    leases.complete_outbox_event(event.id, token)
    assert event.status == OutboxStatus.PROCESSED
    assert event.processed_at is not None
    assert event.lease_owner is None
    assert event.lease_token is None
    assert event.lease_expires_at is None


def test_completion_rejects_wrong_token(outbox_factory):
    event = outbox_factory()
    leases.claim_outbox_events(worker_id="worker-a", batch_size=1)
    with pytest.raises(leases.LeaseLostError):
        leases.complete_outbox_event(event.id, "not-the-token")


def test_retry_returns_outbox_to_pending_and_sets_backoff(outbox_factory, monkeypatch):
    event = outbox_factory()
    _, token = leases.claim_outbox_events(worker_id="worker-a", batch_size=1)[0]
    monkeypatch.setattr(leases, "_retry_delay", lambda attempts: 30)
    before = datetime.now(timezone.utc)
    will_retry = leases.retry_outbox_event(event.id, token, "Temporary failure")
    assert will_retry is True
    assert event.status == OutboxStatus.PENDING
    assert event.last_error == "Temporary failure"
    assert event.available_at >= before + timedelta(seconds=29)
    assert event.lease_token is None


def test_retry_dead_letters_final_attempt(outbox_factory):
    event = outbox_factory(max_attempts=1)
    _, token = leases.claim_outbox_events(worker_id="worker-a", batch_size=1)[0]
    assert leases.retry_outbox_event(event.id, token, "permanent failure") is False
    assert event.status == OutboxStatus.DEAD_LETTER
    assert event.dead_lettered_at is not None


def test_notification_cannot_be_claimed_before_scheduled_at(notification_factory):
    notification = notification_factory(
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    assert leases.claim_notifications(worker_id="worker-a", batch_size=1) == []
    assert notification.status == NotificationStatus.PENDING


def test_notification_retry_preserves_scheduled_at(notification_factory, monkeypatch):
    scheduled = datetime.now(timezone.utc) - timedelta(minutes=5)
    notification = notification_factory(scheduled_at=scheduled)
    _, token = leases.claim_notifications(worker_id="worker-a", batch_size=1)[0]
    monkeypatch.setattr(leases, "_retry_delay", lambda attempts: 20)
    assert leases.retry_notification(notification.id, token, "mail server down") is True
    assert notification.scheduled_at == scheduled
    assert notification.available_at > datetime.now(timezone.utc)
    assert notification.status == NotificationStatus.PENDING
    assert notification.last_error == "mail server down"


def test_notification_claim_and_completion_persist_provider_message_id(
    notification_factory,
):
    notification = notification_factory()
    claimed = leases.claim_notifications(worker_id="mailer", batch_size=1)
    assert claimed[0][0].id == notification.id
    _, token = claimed[0]
    assert notification.status == NotificationStatus.SENDING
    leases.complete_notification(
        notification.id,
        token,
        provider_message_id="provider-msg-123",
    )
    assert notification.status == NotificationStatus.SENT
    assert notification.provider_message_id == "provider-msg-123"
    assert notification.sent_at is not None
    assert notification.lease_token is None


def test_webhook_claim_load_and_completion_requires_verified_event():
    event = _webhook()
    _, token = leases.claim_payment_webhooks(worker_id="webhook-worker", batch_size=1)[
        0
    ]
    loaded = leases.load_payment_webhook_for_processing(
        event_id=event.id,
        lease_token=token,
    )
    assert loaded.id == event.id
    leases.complete_payment_webhook(event.id, token)
    assert event.status == PaymentWebhookStatus.PROCESSED
    assert event.processed_at is not None
    assert event.lease_token is None


def test_webhook_load_rejects_wrong_token():
    event = _webhook()
    leases.claim_payment_webhooks(worker_id="webhook-worker", batch_size=1)
    with pytest.raises(leases.LeaseLostError):
        leases.load_payment_webhook_for_processing(
            event_id=event.id,
            lease_token="wrong",
        )


def test_claim_validates_arguments(outbox_factory):
    outbox_factory()
    with pytest.raises(ValueError):
        leases.claim_outbox_events(worker_id="worker", batch_size=0)
    with pytest.raises(ValueError):
        leases.claim_outbox_events(worker_id="worker", lease_seconds=4)
    with pytest.raises(ValueError):
        leases.claim_outbox_events(worker_id=" ")


def test_worker_id_length_is_limited(outbox_factory):
    outbox_factory()
    with pytest.raises(ValueError, match="100 characters"):
        leases.claim_outbox_events(worker_id="w" * 101)


def test_completion_refreshes_lease_after_heartbeat_renewal(
    app,
    outbox_factory,
    monkeypatch,
):
    """A long-running worker must complete using the renewed DB lease value."""
    base = datetime.now(timezone.utc) + timedelta(seconds=1)
    clock = [base]
    monkeypatch.setattr(leases, "_now", lambda: clock[0])
    event = outbox_factory()
    _, token = leases.claim_outbox_events(
        worker_id="worker-a", batch_size=1, lease_seconds=5,
    )[0]
    db.session.commit()
    # Reload after commit so this session now holds a non-expired ORM object
    # with the old lease value. A second app context will renew the DB row.
    stale_expiry = event.lease_expires_at

    clock[0] = base + timedelta(seconds=3)
    with app.app_context():
        leases.renew_outbox_lease(event.id, token, lease_seconds=5)
        db.session.commit()

    clock[0] = base + timedelta(seconds=6)
    assert stale_expiry < clock[0]
    # This fails unless _get_owned_row refreshes an ORM identity already cached
    # in the worker's session after the heartbeat changed lease_expires_at.
    leases.complete_outbox_event(event.id, token)
    assert event.status == OutboxStatus.PROCESSED


def test_final_webhook_retry_becomes_dead_letter():
    event = _webhook()
    event.max_attempts = 1
    _, token = leases.claim_payment_webhooks(worker_id="webhook-worker", batch_size=1)[
        0
    ]
    assert leases.retry_payment_webhook(
        event.id,
        token,
        "provider payload invalid",
    ) is False
    assert event.status == PaymentWebhookStatus.DEAD_LETTER
    assert event.dead_lettered_at is not None
    assert event.lease_token is None
