from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from web import db
from web.models.availability import AvailabilityException, AvailabilityRule
from web.models.lesson import LessonStatus
from web.services.booking import has_booking_conflict, save_booking


def test_overlapping_active_availability_rules_are_rejected():
    db.session.add(
        AvailabilityRule(
            weekday=0,
            start_time=time(9),
            end_time=time(11),
            is_active=True,
        ),
    )
    db.session.flush()
    db.session.add(
        AvailabilityRule(
            weekday=0,
            start_time=time(10),
            end_time=time(12),
            is_active=True,
        ),
    )
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_adjacent_active_availability_rules_are_allowed():
    db.session.add_all([
        AvailabilityRule(
            weekday=0,
            start_time=time(9),
            end_time=time(11),
            is_active=True,
        ),
        AvailabilityRule(
            weekday=0,
            start_time=time(11),
            end_time=time(12),
            is_active=True,
        ),
    ])
    db.session.flush()


def test_same_time_on_different_weekdays_is_allowed():
    db.session.add_all([
        AvailabilityRule(
            weekday=0,
            start_time=time(9),
            end_time=time(11),
            is_active=True,
        ),
        AvailabilityRule(
            weekday=1,
            start_time=time(9),
            end_time=time(11),
            is_active=True,
        ),
    ])
    db.session.flush()


def test_inactive_availability_rule_does_not_block_active_rule():
    db.session.add_all([
        AvailabilityRule(
            weekday=0,
            start_time=time(9),
            end_time=time(11),
            is_active=False,
        ),
        AvailabilityRule(
            weekday=0,
            start_time=time(10),
            end_time=time(12),
            is_active=True,
        ),
    ])
    db.session.flush()


def test_all_day_exception_blocks_timed_exception():
    db.session.add(
        AvailabilityException(
            date=date(2030, 1, 1),
            start_time=None,
            end_time=None,
            is_available=False,
            reason="Holiday",
        ),
    )
    db.session.flush()
    db.session.add(
        AvailabilityException(
            date=date(2030, 1, 1),
            start_time=time(9),
            end_time=time(10),
            is_available=True,
        ),
    )
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_overlapping_exceptions_on_same_date_are_rejected():
    db.session.add(
        AvailabilityException(
            date=date(2030, 1, 2),
            start_time=time(9),
            end_time=time(11),
            is_available=False,
        ),
    )
    db.session.flush()
    db.session.add(
        AvailabilityException(
            date=date(2030, 1, 2),
            start_time=time(10),
            end_time=time(12),
            is_available=True,
        ),
    )
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_adjacent_exceptions_and_different_dates_are_allowed():
    db.session.add_all([
        AvailabilityException(
            date=date(2030, 1, 3),
            start_time=time(9),
            end_time=time(11),
            is_available=False,
        ),
        AvailabilityException(
            date=date(2030, 1, 3),
            start_time=time(11),
            end_time=time(12),
            is_available=True,
        ),
        AvailabilityException(
            date=date(2030, 1, 4),
            start_time=time(9),
            end_time=time(11),
            is_available=True,
        ),
    ])
    db.session.flush()


def test_invalid_exception_time_pair_is_rejected():
    exception = AvailabilityException(
        date=date(2030, 1, 5),
        start_time=time(11),
        end_time=time(10),
        is_available=False,
    )
    db.session.add(exception)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_overlapping_active_lessons_are_rejected(lesson_factory):
    start = datetime(2030, 2, 1, 9, tzinfo=timezone.utc)
    lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    from web.models.lesson import Lesson
    from web.models.user import User
    from web.models.lesson import LessonType
    student = db.session.query(User).filter_by(role="student").first()
    admin = db.session.query(User).filter_by(role="admin").first()
    lesson_type = db.session.query(LessonType).first()
    db.session.add(
        Lesson(
            student_id=student.id,
            created_by_id=admin.id,
            lesson_type_id=lesson_type.id,
            start_at=start + timedelta(minutes=30),
            end_at=start + timedelta(minutes=90),
            status=LessonStatus.BOOKED,
        ),
    )
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_cancelled_lesson_does_not_block_new_lesson(lesson_factory):
    start = datetime(2030, 3, 1, 9, tzinfo=timezone.utc)
    cancelled = lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    # The database requires a cancellation timestamp and a recorded decision.
    cancelled.status = LessonStatus.CANCELLED
    cancelled.cancelled_at = start - timedelta(days=1)
    cancelled.credit_refund_decided_at = start
    db.session.flush()
    from web.models.lesson import Lesson
    from web.models.user import User
    from web.models.lesson import LessonType
    student = db.session.query(User).filter_by(role="student").first()
    admin = db.session.query(User).filter_by(role="admin").first()
    lesson_type = db.session.query(LessonType).first()
    db.session.add(
        Lesson(
            student_id=student.id, created_by_id=admin.id,
            lesson_type_id=lesson_type.id,
            start_at=start + timedelta(minutes=15),
            end_at=start + timedelta(minutes=75),
            status=LessonStatus.BOOKED,
        ),
    )
    db.session.flush()


def test_booking_conflict_query_ignores_cancelled_lessons(lesson_factory):
    start = datetime(2030, 4, 1, 9, tzinfo=timezone.utc)
    lesson = lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    lesson.status = LessonStatus.CANCELLED
    lesson.cancelled_at = start - timedelta(minutes=1)
    lesson.credit_refund_decided_at = start
    db.session.flush()
    assert has_booking_conflict(
        start + timedelta(minutes=10),
        start + timedelta(minutes=40),
    ) is False


def test_booking_conflict_query_detects_overlap(lesson_factory):
    start = datetime(2030, 4, 2, 9, tzinfo=timezone.utc)
    lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    assert has_booking_conflict(
        start + timedelta(minutes=15),
        start + timedelta(minutes=30),
    ) is True


def test_save_booking_translates_exclusion_constraint_to_value_error(lesson_factory):
    start = datetime(2030, 4, 3, 9, tzinfo=timezone.utc)
    lesson_factory(start_at=start, end_at=start + timedelta(hours=1))
    # Use a separate set of related records after the first lesson exists.
    from web.models.lesson import Lesson, LessonType
    from web.models.user import User
    student = db.session.query(User).filter_by(role="student").first()
    admin = db.session.query(User).filter_by(role="admin").first()
    lesson_type = db.session.query(LessonType).first()
    candidate = Lesson(
        student_id=student.id,
        created_by_id=admin.id,
        lesson_type_id=lesson_type.id,
        start_at=start + timedelta(minutes=10),
        end_at=start + timedelta(minutes=50),
        status=LessonStatus.BOOKED,
    )
    with pytest.raises(ValueError, match="just been booked"):
        save_booking(candidate)
