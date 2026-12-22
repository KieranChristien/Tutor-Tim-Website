"""Continuously process Tutor Tim authentication email notifications.
The queue is PostgreSQL-backed; no separate Redis broker is required for
this worker because the application already uses database row locks and
notification leases.
"""

from __future__ import annotations

import logging
import signal
import socket
from threading import Event
from uuid import uuid4

from web import create_app
from web.config.extensions import db
from web.models.notification import AuthNotificationTemplate, NotificationChannel
from web.services.auth.notifications import handle_auth_email_notification
from web.services.queue.workers import run_notification_batch

logger = logging.getLogger("tutor_tim.email_notifications")

AUTH_EMAIL_TEMPLATE_KEYS: tuple[AuthNotificationTemplate, ...] = (
    AuthNotificationTemplate.EMAIL_CHANGE_CONFIRMATION,
    AuthNotificationTemplate.EMAIL_CHANGE_RECOVERY,
    AuthNotificationTemplate.EMAIL_VERIFICATION,
    AuthNotificationTemplate.PASSWORD_RESET,
    AuthNotificationTemplate.PASSWORD_CHANGE_ALERT,
)

IDLE_POLL_SECONDS = 3
ERROR_RETRY_SECONDS = 5
BATCH_SIZE = 5


def main() -> None:
    app = create_app()
    stop_event = Event()

    def request_shutdown(_signum, _frame) -> None:
        logger.info("Shutdown signal received; stopping after current batch.")
        stop_event.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    worker_id = f"{socket.gethostname()}:{uuid4().hex[:12]}"

    with app.app_context():
        logger.info("Authentication email worker started: %s", worker_id)

        while not stop_event.is_set():
            idle = False
            failed = False

            try:
                result = run_notification_batch(
                    handle_auth_email_notification,
                    worker_id=worker_id,
                    batch_size=BATCH_SIZE,
                    channel=NotificationChannel.EMAIL,
                    template_keys=AUTH_EMAIL_TEMPLATE_KEYS,
                )

                logger.info(
                    "Authentication email batch completed. worker_id=%s result=%s",
                    worker_id,
                    result,
                )

                idle = result["claimed"] == 0

            except Exception:
                db.session.rollback()
                logger.exception("Authentication email batch failed.")
                failed = True

            finally:
                # Do not retain a DB session/connection between polling cycles.
                db.session.remove()

            if stop_event.is_set():
                break

            if failed:
                stop_event.wait(ERROR_RETRY_SECONDS)
            elif idle:
                stop_event.wait(IDLE_POLL_SECONDS)

        logger.info("Authentication email worker stopped: %s", worker_id)


if __name__ == "__main__":
    main()
