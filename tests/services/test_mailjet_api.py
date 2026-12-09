from unittest.mock import MagicMock, Mock

import pytest

from web.services import mailjet_api


# ==================================================
# FIXTURES
# ==================================================

@pytest.fixture
def mailjet_setup(app, monkeypatch):
    """Provide a mocked Mailjet client and response."""

    app.config.update(
        MAILJET_API_KEY="test-api-key",
        MAILJET_SECRET_KEY="test-secret-key",
        MAIL_FROM_EMAIL="noreply@example.test",
        MAIL_FROM_NAME="Tutor Tim",
    )

    # Mock the Mailjet SDK constructor.
    mock_client_class = MagicMock(
        name="MailjetClient",
    )

    # Configure the client returned by the context manager.
    mock_client = (
        mock_client_class.return_value
        .__enter__.return_value
    )

    # Mock the HTTP response returned by Mailjet.
    mock_response = Mock(
        name="MailjetResponse",
    )

    mock_response.status_code = 200

    mock_response.json.return_value = {
        "Messages": [
            {
                "Status": "success",
                "To": [
                    {
                        "Email": "student@example.test",
                        "MessageID": 123456789,
                    }
                ],
            }
        ]
    }

    mock_client.send.create.return_value = mock_response

    # Replace the real SDK client.
    monkeypatch.setattr(
        mailjet_api,
        "Client",
        mock_client_class,
    )

    return {
        "client_class": mock_client_class,
        "client": mock_client,
        "response": mock_response,
    }


# ==================================================
# SUCCESSFUL EMAIL DELIVERY
# ==================================================

def test_send_transactional_email_returns_message_id(
        app,
        mailjet_setup,
):
    with app.app_context():
        message_id = mailjet_api.send_transactional_email(
            recipient="student@example.test",
            subject="Test email",
            text_part="This is a test.",
            html_part="<p>This is a test.</p>",
        )

    assert message_id == "123456789"


def test_send_transactional_email_creates_client_with_correct_configuration(
        app,
        mailjet_setup,
):
    with app.app_context():
        mailjet_api.send_transactional_email(
            recipient="student@example.test",
            subject="Test",
            text_part="Test",
            html_part="<p>Test</p>",
        )

    mailjet_setup["client_class"].assert_called_once_with(
        auth=(
            "test-api-key",
            "test-secret-key",
        ),
        version="v3.1",
        timeout=mailjet_api.MAILJET_TIMEOUT,
    )


def test_send_transactional_email_uses_correct_payload(
        app,
        mailjet_setup,
):
    with app.app_context():
        mailjet_api.send_transactional_email(
            recipient="student@example.test",
            subject="Lesson confirmation",
            text_part="Your lesson has been confirmed.",
            html_part="<p>Your lesson has been confirmed.</p>",
        )

    expected_payload = {
        "Messages": [
            {
                "From": {
                    "Email": "noreply@example.test",
                    "Name": "Tutor Tim",
                },
                "To": [
                    {
                        "Email": "student@example.test",
                    }
                ],
                "Subject": "Lesson confirmation",
                "TextPart": "Your lesson has been confirmed.",
                "HTMLPart": (
                    "<p>Your lesson has been confirmed.</p>"
                ),
            }
        ]
    }

    mailjet_setup["client"].send.create.assert_called_once_with(
        data=expected_payload,
    )


def test_mailjet_client_context_manager_is_closed(
        app,
        mailjet_setup,
):
    with app.app_context():
        mailjet_api.send_transactional_email(
            recipient="student@example.test",
            subject="Test",
            text_part="Test",
            html_part="<p>Test</p>",
        )

    mock_context = (
        mailjet_setup["client_class"].return_value
    )

    mock_context.__enter__.assert_called_once_with()

    mock_context.__exit__.assert_called_once_with(
        None,
        None,
        None,
    )


# ==================================================
# CONFIGURATION VALIDATION
# ==================================================

@pytest.mark.parametrize(
    "missing_variable",
    [
        "MAILJET_API_KEY",
        "MAILJET_SECRET_KEY",
    ],
)
def test_send_transactional_email_rejects_missing_credentials(
        app,
        mailjet_setup,
        missing_variable,
):
    app.config[missing_variable] = None

    with app.app_context():
        with pytest.raises(
                RuntimeError,
                match="Mailjet credentials are not configured",
        ):
            mailjet_api.send_transactional_email(
                recipient="student@example.test",
                subject="Test",
                text_part="Test",
                html_part="<p>Test</p>",
            )

    # The SDK must never be instantiated without credentials.
    mailjet_setup["client_class"].assert_not_called()


# ==================================================
# HTTP RESPONSE VALIDATION
# ==================================================

@pytest.mark.parametrize(
    "status_code",
    [
        400,
        401,
        403,
        429,
        500,
        502,
        503,
    ],
)
def test_send_transactional_email_rejects_http_errors(
        app,
        mailjet_setup,
        status_code,
):
    mailjet_setup["response"].status_code = status_code

    with app.app_context():
        with pytest.raises(
                RuntimeError,
                match=f"HTTP {status_code}",
        ):
            mailjet_api.send_transactional_email(
                recipient="student@example.test",
                subject="Test",
                text_part="Test",
                html_part="<p>Test</p>",
            )

    # We should not parse the response body after an HTTP failure.
    mailjet_setup["response"].json.assert_not_called()


# ==================================================
# MAILJET MESSAGE VALIDATION
# ==================================================

@pytest.mark.parametrize(
    "body",
    [
        {},
        {"Messages": []},
        {"Messages": None},
        {
            "Messages": [
                {
                    "Status": "error",
                }
            ]
        },
        {
            "Messages": [
                {
                    "Status": "queued",
                }
            ]
        },
    ],
)
def test_send_transactional_email_rejects_unsuccessful_messages(
        app,
        mailjet_setup,
        body,
):
    mailjet_setup["response"].json.return_value = body

    with app.app_context():
        with pytest.raises(
                RuntimeError,
                match="Mailjet did not accept",
        ):
            mailjet_api.send_transactional_email(
                recipient="student@example.test",
                subject="Test",
                text_part="Test",
                html_part="<p>Test</p>",
            )


def test_send_transactional_email_returns_none_without_recipients(
        app,
        mailjet_setup,
):
    mailjet_setup["response"].json.return_value = {
        "Messages": [
            {
                "Status": "success",
                "To": [],
            }
        ]
    }

    with app.app_context():
        result = mailjet_api.send_transactional_email(
            recipient="student@example.test",
            subject="Test",
            text_part="Test",
            html_part="<p>Test</p>",
        )

    assert result is None


def test_send_transactional_email_returns_none_without_message_id(
        app,
        mailjet_setup,
):
    mailjet_setup["response"].json.return_value = {
        "Messages": [
            {
                "Status": "success",
                "To": [
                    {
                        "Email": "student@example.test",
                    }
                ],
            }
        ]
    }

    with app.app_context():
        result = mailjet_api.send_transactional_email(
            recipient="student@example.test",
            subject="Test",
            text_part="Test",
            html_part="<p>Test</p>",
        )

    assert result is None


# ==================================================
# EXTERNAL SERVICE FAILURES
# ==================================================

def test_send_transactional_email_propagates_timeout(
        app,
        mailjet_setup,
):
    mailjet_setup["client"].send.create.side_effect = (
        TimeoutError("Mailjet request timed out.")
    )

    with app.app_context():
        with pytest.raises(
                TimeoutError,
                match="timed out",
        ):
            mailjet_api.send_transactional_email(
                recipient="student@example.test",
                subject="Test",
                text_part="Test",
                html_part="<p>Test</p>",
            )

    mock_context = (
        mailjet_setup["client_class"].return_value
    )

    # The context manager must still close after an exception.
    assert mock_context.__exit__.called

    exception_args = mock_context.__exit__.call_args.args

    assert exception_args[0] is TimeoutError


def test_send_transactional_email_propagates_connection_error(
        app,
        mailjet_setup,
):
    mailjet_setup["client"].send.create.side_effect = (
        ConnectionError("Unable to connect to Mailjet.")
    )

    with app.app_context():
        with pytest.raises(
                ConnectionError,
                match="Unable to connect",
        ):
            mailjet_api.send_transactional_email(
                recipient="student@example.test",
                subject="Test",
                text_part="Test",
                html_part="<p>Test</p>",
            )
