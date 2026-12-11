import pytest

from flask import get_flashed_messages

from web import db
from web.models.lesson import LessonType
from web.services.database import commit_session


def test_commit_session_commits_and_flashes_success(app, lesson_type_factory):
    lesson_type = lesson_type_factory(name="Commit helper test")
    with app.test_request_context("/"):
        assert commit_session(success_message="Saved") is True
        messages = get_flashed_messages(with_categories=True)
    assert ("success", "Saved") in messages
    assert db.session.get(LessonType, lesson_type.id) is not None


def test_commit_session_rolls_back_integrity_error_and_flashes(
    app,
    lesson_type_factory,
):
    existing = lesson_type_factory(name="Duplicate name")
    existing_id = existing.id

    # Make sure the original record survives the failed transaction.
    db.session.commit()

    db.session.add(
        LessonType(
            name="Duplicate name",
            duration_minutes=60,
            slot_interval_minutes=60,
        ),
    )

    with app.test_request_context("/"):
        result = commit_session(
            error_message="Could not save",
            integrity_error_message="That value already exists",
        )
        messages = get_flashed_messages(with_categories=True)

    assert result is False
    assert ("error", "That value already exists") in messages

    # The original record must still exist after rollback.
    assert db.session.get(LessonType, existing_id) is not None


def test_commit_session_does_not_flash_without_request_context(lesson_type_factory):
    lesson_type_factory(name="No request context")
    assert commit_session(success_message="Saved") is True


def test_commit_session_does_not_swallow_programming_errors(monkeypatch):
    def fail_flush(*args, **kwargs):
        raise RuntimeError("programming defect")

    monkeypatch.setattr(db.session(), "flush", fail_flush)
    with pytest.raises(RuntimeError, match="programming defect"):
        commit_session()
