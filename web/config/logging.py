"""Central application logging configuration."""

from __future__ import annotations

import logging
import sys
import time

from flask import Flask, g, has_request_context, request


class RequestContextFilter(logging.Filter):
    """Attach safe request context to application log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if has_request_context():
            record.request_id = getattr(g, "request_id", "-")
            record.request_method = request.method
            record.request_endpoint = request.endpoint or "-"
        else:
            # Background workers and CLI commands have no HTTP request.
            record.request_id = "-"
            record.request_method = "-"
            record.request_endpoint = "-"

        return True


class UTCFormatter(logging.Formatter):
    """Format log timestamps in UTC."""

    converter = time.gmtime


def configure_logging(app: Flask) -> None:
    """Configure consistent application-wide logging."""

    level_name = str(
        app.config.get("LOG_LEVEL", "INFO"),
    ).upper()

    levels = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }

    if level_name not in levels:
        raise RuntimeError(
            "LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL.",
        )

    level = levels[level_name]

    formatter = UTCFormatter(
        (
            "%(asctime)s.%(msecs)03dZ "
            "%(levelname)s "
            "%(name)s "
            "request_id=%(request_id)s "
            "method=%(request_method)s "
            "endpoint=%(request_endpoint)s "
            "%(message)s"
        ),
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Add a console handler only when the host has not already
    # configured logging handlers.
    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(level)
        root_logger.addHandler(handler)

    # Apply the standard format and request context to root handlers.
    for handler in root_logger.handlers:
        if handler.formatter is None:
            handler.setFormatter(formatter)

        if not any(
                isinstance(existing_filter, RequestContextFilter)
                        for existing_filter in handler.filters
        ):
            handler.addFilter(RequestContextFilter())

    # Flask application logs propagate to the root logger.
    app.logger.setLevel(level)
    app.logger.propagate = True

    # Avoid logging complete SQL statements or routine development
    # server access messages.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
