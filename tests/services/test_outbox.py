import pytest

from sqlalchemy import select

from web import db
from web.models.outbox import OutboxEvent
from web.services.outbox import OutboxEventConflictError, enqueue_outbox_event


def test_enqueue_creates_event_without_committing(db_session):
    event = enqueue_outbox_event(
        "lesson.booked",
        {"lesson_id": 10},
        event_key="lesson:10:booked",
        aggregate_type="lesson",
        aggregate_id=10,
    )
    assert event.id is not None
    assert event.event_type == "lesson.booked"
    assert event.aggregate_id == "10"
    assert event.payload == {"lesson_id": 10}
    db_session.rollback()
    assert db.session.scalar(select(OutboxEvent.id)) is None


def test_identical_event_key_returns_existing_event(outbox_factory):
    first = outbox_factory(
        event_type="lesson.booked",
        event_key="lesson:42:booked",
        payload={"lesson_id": 42},
    )
    second = enqueue_outbox_event(
        "lesson.booked",
        {"lesson_id": 42},
        event_key="lesson:42:booked",
        aggregate_type="test",
        aggregate_id=1,
    )
    assert second.id == first.id


def test_same_event_key_with_different_payload_conflicts(outbox_factory):
    outbox_factory(event_key="same-key", payload={"value": 1})
    with pytest.raises(OutboxEventConflictError):
        enqueue_outbox_event(
            "test.event", {"value": 2}, event_key="same-key",
            aggregate_type="test", aggregate_id=1,
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"event_type": ""},
        {"event_key": ""},
        {"event_key": "x" * 161},
        {"aggregate_type": ""},
        {"aggregate_type": "x" * 101},
        {"aggregate_id": ""},
        {"aggregate_id": "x" * 65},
        {"payload": []},
        {"max_attempts": 0},
        {"max_attempts": True},
        {"schema_version": 0},
        {"schema_version": True},
    ],
)
def test_enqueue_rejects_invalid_arguments(kwargs):
    values = {
        "event_type": "test.event",
        "payload": {},
        "event_key": "test-key",
        "aggregate_type": "test",
        "aggregate_id": 1,
        "max_attempts": 12,
        "schema_version": 1,
    }
    values.update(kwargs)
    with pytest.raises(ValueError):
        enqueue_outbox_event(**values)


def test_duplicate_event_key_with_changed_aggregate_conflicts(outbox_factory):
    outbox_factory(event_key="same-key", payload={"x": 1})
    with pytest.raises(OutboxEventConflictError):
        enqueue_outbox_event(
            "test.event", {"x": 1}, event_key="same-key",
            aggregate_type="different", aggregate_id=1,
        )
