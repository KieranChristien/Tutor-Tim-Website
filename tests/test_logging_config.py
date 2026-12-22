import logging
import re

import pytest

from web.config.logging import RequestContextFilter, configure_logging


def test_request_context_filter_adds_request_details(app):
    request_filter = RequestContextFilter()

    with app.test_request_context("/privacy"):
        from flask import g

        g.request_id = "test-request-123"

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Test message",
            args=(),
            exc_info=None,
        )

        assert request_filter.filter(record) is True

        assert record.request_id == "test-request-123"
        assert record.request_method == "GET"
        assert record.request_endpoint is None or isinstance(
            record.request_endpoint,
            str,
        )


def test_request_context_filter_handles_background_logging():
    request_filter = RequestContextFilter()

    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Background worker test",
        args=(),
        exc_info=None,
    )

    assert request_filter.filter(record) is True

    assert record.request_id == "-"
    assert record.request_method == "-"
    assert record.request_endpoint == "-"


def test_configure_logging_rejects_invalid_log_level(app):
    app.config["LOG_LEVEL"] = "VERBOSE"

    with pytest.raises(RuntimeError):
        configure_logging(app)


def test_response_contains_unique_request_id(client):
    first_response = client.get("/privacy")
    second_response = client.get("/privacy")

    first_id = first_response.headers["X-Request-ID"]
    second_id = second_response.headers["X-Request-ID"]

    assert re.fullmatch(r"[0-9a-f]{32}", first_id)
    assert re.fullmatch(r"[0-9a-f]{32}", second_id)

    assert first_id != second_id
