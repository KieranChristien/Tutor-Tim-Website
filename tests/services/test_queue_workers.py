import time

from sqlalchemy import select

from web import db
from web.models.outbox import OutboxEvent, OutboxStatus
from web.models.notification import NotificationStatus
from web.services import queue_workers


def test_outbox_worker_processes_registered_handler(outbox_factory):
    event = outbox_factory(event_type="test.process")
    handled = []
    result = queue_workers.run_outbox_batch(
        {"test.process": lambda item: handled.append(item.id)},
        worker_id="outbox-worker",
        batch_size=1,
    )
    assert handled == [event.id]
    assert result == {
        "claimed": 1, "processed": 1, "retried": 0, "dead_lettered": 0, "failed": 0,
    }
    assert event.status == OutboxStatus.PROCESSED


def test_outbox_worker_retries_handler_failure(outbox_factory, monkeypatch):
    event = outbox_factory(event_type="test.fail")
    monkeypatch.setattr(
        queue_workers,
        "_call_with_lease_heartbeat",
        lambda operation, **kwargs: operation(),
    )

    def fail(_event):
        raise RuntimeError("temporary handler error")

    result = queue_workers.run_outbox_batch(
        {"test.fail": fail}, worker_id="outbox-worker", batch_size=1,
    )
    assert result["retried"] == 1
    assert event.status == OutboxStatus.PENDING
    assert event.last_error == "temporary handler error"


def test_missing_outbox_handler_is_retried(outbox_factory, monkeypatch):
    event = outbox_factory(event_type="unregistered")
    monkeypatch.setattr(
        queue_workers,
        "_call_with_lease_heartbeat",
        lambda operation, **kwargs: operation(),
    )
    result = queue_workers.run_outbox_batch({}, worker_id="outbox-worker", batch_size=1)
    assert result["retried"] == 1
    assert event.status == OutboxStatus.PENDING


def test_outbox_worker_renews_lease_during_handler(app, outbox_factory, monkeypatch):
    event = outbox_factory(event_type="slow.handler")
    original_interval = queue_workers._heartbeat_interval_seconds
    monkeypatch.setattr(
        queue_workers,
        "_heartbeat_interval_seconds",
        lambda _seconds: 0.01,
    )
    observed = {}

    def handler(item):
        initial = db.session.scalar(
            select(OutboxEvent.lease_expires_at).where(OutboxEvent.id == item.id),
        )
        time.sleep(0.08)
        renewed = db.session.scalar(
            select(OutboxEvent.lease_expires_at).where(OutboxEvent.id == item.id),
        )
        observed["initial"] = initial
        observed["renewed"] = renewed

    result = queue_workers.run_outbox_batch(
        {"slow.handler": handler}, worker_id="heartbeat-worker",
        batch_size=1, lease_seconds=5,
    )
    assert result["processed"] == 1
    assert observed["renewed"] > observed["initial"]
    assert event.status == OutboxStatus.PROCESSED


def test_worker_processes_only_one_leased_item_at_a_time(outbox_factory, monkeypatch):
    first = outbox_factory(event_type="ordered")
    second = outbox_factory(event_type="ordered")
    claim_batch_sizes = []
    original_claim = queue_workers.claim_outbox_events

    def recording_claim(**kwargs):
        claim_batch_sizes.append(kwargs["batch_size"])
        return original_claim(**kwargs)

    monkeypatch.setattr(queue_workers, "claim_outbox_events", recording_claim)
    result = queue_workers.run_outbox_batch(
        {"ordered": lambda _event: None}, worker_id="one-at-a-time", batch_size=2,
    )
    assert result["processed"] == 2
    assert claim_batch_sizes == [1, 1]
    assert first.status == OutboxStatus.PROCESSED
    assert second.status == OutboxStatus.PROCESSED


def test_notification_worker_persists_provider_message_id(notification_factory):
    notification = notification_factory()
    result = queue_workers.run_notification_batch(
        lambda _notification: "email-provider-id",
        worker_id="notification-worker",
        batch_size=1,
    )
    assert result["sent"] == 1
    assert notification.status == NotificationStatus.SENT
    assert notification.provider_message_id == "email-provider-id"


def test_worker_batch_size_validation(outbox_factory):
    outbox_factory()
    import pytest
    with pytest.raises(ValueError):
        queue_workers.run_outbox_batch({}, worker_id="worker", batch_size=0)


def test_webhook_worker_processes_and_acknowledges_verified_event():
    from web.models.payment import PaymentProvider, PaymentWebhookStatus
    from web.services.payment_webhooks import VerifiedWebhook, persist_verified_webhook

    event, _ = persist_verified_webhook(
        VerifiedWebhook(
            provider=PaymentProvider.PAYFAST,
            provider_event_id="worker-webhook-1",
            event_type="payment.success",
            raw_body=b'{"id":"worker-webhook-1"}',
            payload={"id": "worker-webhook-1"},
        ),
    )
    handled = []
    result = queue_workers.run_payment_webhook_batch(
        {"payment.success": lambda item: handled.append(item.id)},
        worker_id="webhook-worker",
        batch_size=1,
    )
    assert handled == [event.id]
    assert result["processed"] == 1
    assert event.status == PaymentWebhookStatus.PROCESSED


def test_webhook_worker_retries_handler_failure(monkeypatch):
    from web.models.payment import PaymentProvider, PaymentWebhookStatus
    from web.services.payment_webhooks import VerifiedWebhook, persist_verified_webhook

    event, _ = persist_verified_webhook(
        VerifiedWebhook(
            provider=PaymentProvider.PAYFAST,
            provider_event_id="worker-webhook-fail",
            event_type="payment.failed",
            raw_body=b'{"id":"worker-webhook-fail"}',
            payload={"id": "worker-webhook-fail"},
        ),
    )
    monkeypatch.setattr(
        queue_workers, "_call_with_lease_heartbeat",
        lambda operation, **kwargs: operation(),
    )

    def fail(_event):
        raise RuntimeError("temporary webhook handler error")

    result = queue_workers.run_payment_webhook_batch(
        {"payment.failed": fail}, worker_id="webhook-worker", batch_size=1,
    )
    assert result["retried"] == 1
    assert event.status == PaymentWebhookStatus.PENDING
    assert event.last_error == "temporary webhook handler error"


def test_notification_worker_retries_provider_failure(
    notification_factory, monkeypatch,
):
    notification = notification_factory()
    monkeypatch.setattr(
        queue_workers, "_call_with_lease_heartbeat",
        lambda operation, **kwargs: operation(),
    )

    def fail(_notification):
        raise RuntimeError("temporary email provider failure")

    result = queue_workers.run_notification_batch(
        fail, worker_id="notification-worker", batch_size=1,
    )
    assert result["retried"] == 1
    assert notification.status == NotificationStatus.PENDING
    assert notification.last_error == "temporary email provider failure"
    assert notification.lease_token is None


def test_notification_worker_marks_final_attempt_failed(
    notification_factory, monkeypatch,
):
    notification = notification_factory(max_attempts=1)
    monkeypatch.setattr(
        queue_workers, "_call_with_lease_heartbeat",
        lambda operation, **kwargs: operation(),
    )

    def fail(_notification):
        raise RuntimeError("permanent email provider failure")

    result = queue_workers.run_notification_batch(
        fail, worker_id="notification-worker", batch_size=1,
    )
    assert result["failed"] == 1
    assert notification.status == NotificationStatus.FAILED
    assert notification.last_error == "permanent email provider failure"
    assert notification.lease_token is None
