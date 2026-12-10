from types import SimpleNamespace
import signal

import pytest

from web.models.notification import NotificationChannel
from web.workers import email_notifications as worker


# ==================================================
# TEST HELPERS
# ==================================================

class FakeStopEvent:
    """Deterministic replacement for threading.Event."""

    def __init__(self):
        self.stopped = False
        self.wait_calls = []

    def is_set(self):
        return self.stopped

    def set(self):
        self.stopped = True

    def wait(self, seconds=None):
        self.wait_calls.append(seconds)

        # Stop the worker after the first wait.
        self.stopped = True

        return True


class FakeDatabaseSession:
    """Track worker database clean-up calls."""

    def __init__(self):
        self.rollback_calls = 0
        self.remove_calls = 0

    def rollback(self):
        self.rollback_calls += 1

    def remove(self):
        self.remove_calls += 1


@pytest.fixture
def worker_environment(
        app,
        monkeypatch,
):
    """
    Replace external worker dependencies.

    The real PostgreSQL database and real worker loop are never
    used by these tests.
    """

    stop_event = FakeStopEvent()

    database_session = FakeDatabaseSession()

    registered_signals = {}

    def register_signal(signum, handler):
        registered_signals[signum] = handler

    monkeypatch.setattr(
        worker,
        "create_app",
        lambda: app,
    )

    monkeypatch.setattr(
        worker,
        "Event",
        lambda: stop_event,
    )

    monkeypatch.setattr(
        worker.signal,
        "signal",
        register_signal,
    )

    monkeypatch.setattr(
        worker.socket,
        "gethostname",
        lambda: "pytest-host",
    )

    monkeypatch.setattr(
        worker,
        "uuid4",
        lambda: SimpleNamespace(
            hex="0123456789abcdef",
        ),
    )

    monkeypatch.setattr(
        worker,
        "db",
        SimpleNamespace(
            session=database_session,
        ),
    )

    return {
        "app": app,
        "stop_event": stop_event,
        "database_session": database_session,
        "registered_signals": registered_signals,
    }


# ==================================================
# WORKER STARTUP
# ==================================================

def test_worker_registers_shutdown_signals(
        worker_environment,
        monkeypatch,
):
    registered = worker_environment["registered_signals"]
    stop_event = worker_environment["stop_event"]

    def fake_batch(handler, **kwargs):
        # Simulate SIGTERM arriving while a batch is executing.
        registered[signal.SIGTERM](
            signal.SIGTERM,
            None,
        )

        return {
            "claimed": 1,
            "processed": 1,
            "retried": 0,
            "dead_lettered": 0,
            "failed": 0,
        }

    monkeypatch.setattr(
        worker,
        "run_notification_batch",
        fake_batch,
    )

    worker.main()

    assert signal.SIGTERM in registered
    assert signal.SIGINT in registered

    assert stop_event.is_set() is True

    # The worker must finish the current batch before exiting.
    assert worker_environment[
               "database_session"
           ].remove_calls == 1


# ==================================================
# SUCCESSFUL BATCH PROCESSING
# ==================================================

def test_worker_processes_authentication_email_batches(
        worker_environment,
        monkeypatch,
):
    calls = []

    stop_event = worker_environment["stop_event"]

    def fake_batch(handler, **kwargs):
        calls.append({
            "handler": handler,
            "kwargs": kwargs,
        })

        # Finish this test after the first successful batch.
        stop_event.set()

        return {
            "claimed": 2,
            "processed": 2,
            "retried": 0,
            "dead_lettered": 0,
            "failed": 0,
        }

    monkeypatch.setattr(
        worker,
        "run_notification_batch",
        fake_batch,
    )

    worker.main()

    assert len(calls) == 1

    call = calls[0]

    assert call["handler"] is worker.handle_auth_email_notification

    assert call["kwargs"] == {
        "worker_id": "pytest-host:0123456789ab",
        "batch_size": worker.BATCH_SIZE,
        "channel": NotificationChannel.EMAIL,
        "template_keys": (
            "auth.change_email",
            "auth.email_change_recovery",
            "auth.verify_email",
            "auth.password_reset",
        ),
    }

    assert worker_environment[
               "database_session"
           ].rollback_calls == 0

    assert worker_environment[
               "database_session"
           ].remove_calls == 1


# ==================================================
# IDLE POLLING
# ==================================================

def test_worker_waits_when_no_notifications_are_available(
        worker_environment,
        monkeypatch,
):
    def fake_batch(handler, **kwargs):
        return {
            "claimed": 0,
            "processed": 0,
            "retried": 0,
            "dead_lettered": 0,
            "failed": 0,
        }

    monkeypatch.setattr(
        worker,
        "run_notification_batch",
        fake_batch,
    )

    worker.main()

    assert worker_environment[
               "stop_event"
           ].wait_calls == [
               worker.IDLE_POLL_SECONDS,
           ]

    assert worker_environment[
               "database_session"
           ].remove_calls == 1


# ==================================================
# ERROR HANDLING
# ==================================================

def test_worker_rolls_back_and_waits_after_batch_failure(
        worker_environment,
        monkeypatch,
):
    def fake_batch(handler, **kwargs):
        raise RuntimeError(
            "Simulated notification worker failure."
        )

    monkeypatch.setattr(
        worker,
        "run_notification_batch",
        fake_batch,
    )

    worker.main()

    assert worker_environment[
               "database_session"
           ].rollback_calls == 1

    assert worker_environment[
               "database_session"
           ].remove_calls == 1

    assert worker_environment[
               "stop_event"
           ].wait_calls == [
               worker.ERROR_RETRY_SECONDS,
           ]


# ==================================================
# SESSION CLEANUP
# ==================================================

def test_worker_removes_database_session_after_success(
        worker_environment,
        monkeypatch,
):
    stop_event = worker_environment["stop_event"]

    def fake_batch(handler, **kwargs):
        stop_event.set()

        return {
            "claimed": 1,
            "processed": 1,
            "retried": 0,
            "dead_lettered": 0,
            "failed": 0,
        }

    monkeypatch.setattr(
        worker,
        "run_notification_batch",
        fake_batch,
    )

    worker.main()

    assert worker_environment[
               "database_session"
           ].remove_calls == 1


def test_worker_removes_database_session_after_exception(
        worker_environment,
        monkeypatch,
):
    def fake_batch(handler, **kwargs):
        raise RuntimeError("Worker failure")

    monkeypatch.setattr(
        worker,
        "run_notification_batch",
        fake_batch,
    )

    worker.main()

    assert worker_environment[
               "database_session"
           ].remove_calls == 1


def test_worker_processes_email_recovery_notifications(
        worker_environment,
        monkeypatch,
):
    calls = []

    stop_event = worker_environment["stop_event"]

    def fake_batch(handler, **kwargs):
        calls.append(kwargs)
        stop_event.set()

        return {
            "claimed": 1,
            "processed": 1,
            "retried": 0,
            "dead_lettered": 0,
            "failed": 0,
        }

    monkeypatch.setattr(
        worker,
        "run_notification_batch",
        fake_batch,
    )

    worker.main()

    assert "auth.email_change_recovery" in (
        calls[0]["template_keys"]
    )
