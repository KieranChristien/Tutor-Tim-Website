from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from web.models.lesson import LessonStatus
from web.services.booking import get_constraint_name, has_booking_conflict, save_booking


def test_has_booking_conflict_detects_intersection(lesson_factory):
    start = datetime(2030, 6, 1, 9, tzinfo=timezone.utc)
    lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    assert has_booking_conflict(
        start + timedelta(minutes=20),
        start + timedelta(minutes=40),
    )


def test_has_booking_conflict_allows_adjacent_slots(lesson_factory):
    start = datetime(2030, 6, 2, 9, tzinfo=timezone.utc)
    lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    assert not has_booking_conflict(
        start + timedelta(hours=1),
        start + timedelta(hours=2),
    )


def test_has_booking_conflict_ignores_cancelled_lesson(lesson_factory):
    start = datetime(2030, 6, 3, 9, tzinfo=timezone.utc)
    lesson = lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    lesson.status = LessonStatus.CANCELLED
    lesson.cancelled_at = start - timedelta(minutes=1)
    lesson.credit_refund_decided_at = start
    lesson.credit_refund_eligible = False
    from web import db
    db.session.flush()
    assert not has_booking_conflict(
        start + timedelta(minutes=5),
        start + timedelta(minutes=20),
    )


def test_get_constraint_name_extracts_postgresql_diagnostic():
    error = SimpleNamespace(
        orig=SimpleNamespace(
            diag=SimpleNamespace(
                constraint_name="ex_lessons_no_overlapping_active_times",
            ),
        ),
    )
    assert get_constraint_name(error) == "ex_lessons_no_overlapping_active_times"


def test_get_constraint_name_returns_none_without_diagnostic():
    assert get_constraint_name(
        SimpleNamespace(orig=RuntimeError("database error")),
    ) is None
