from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from web import db
from web.models.lesson import Lesson, LessonStatus


def has_booking_conflict(
        start_at,
        end_at,
) -> bool:
    conflict = db.session.scalar(
        select(Lesson.id)
        .where(
            Lesson.status != LessonStatus.CANCELLED,
            Lesson.start_at < end_at,
            Lesson.end_at > start_at,
        )
        .limit(1)
    )

    return conflict is not None


def get_constraint_name(error):
    original = error.orig
    diagnostics = getattr(original, "diag", None)

    return getattr(
        diagnostics,
        "constraint_name",
        None,
    )


def save_booking(lesson):
    db.session.add(lesson)

    try:
        db.session.flush()

    except IntegrityError as error:
        constraint = get_constraint_name(error)

        db.session.rollback()

        if constraint == "ex_lessons_no_overlapping_active_times":
            raise ValueError(
                "This appointment time has just been booked. "
                "Please select another time."
            ) from error

        raise

    return lesson
