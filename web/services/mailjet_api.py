from flask import current_app
from mailjet_rest import Client

# Retry Configuration
MAILJET_TIMEOUT = 3


def send_transactional_email(
        *,
        recipient: str,
        subject: str,
        text_part: str,
        html_part: str,
) -> str | None:
    """
    Send a transactional email through Mailjet.

    Raises an exception on failure so the notification
    queue can retry the message.
    """

    api_key = current_app.config["MAILJET_API_KEY"]
    secret_key = current_app.config["MAILJET_SECRET_KEY"]

    if not api_key or not secret_key:
        raise RuntimeError(
            "Mailjet credentials are not configured."
        )

    sender_email = current_app.config["MAIL_FROM_EMAIL"]
    sender_name = current_app.config["MAIL_FROM_NAME"]

    data = {
        "Messages": [
            {
                "From": {
                    "Email": sender_email,
                    "Name": sender_name,
                },
                "To": [
                    {
                        "Email": recipient,
                    }
                ],
                "Subject": subject,
                "TextPart": text_part,
                "HTMLPart": html_part,
            }
        ]
    }

    with Client(
            auth=(api_key, secret_key),
            version="v3.1",
            timeout=MAILJET_TIMEOUT,
    ) as client:

        response = client.send.create(data=data)

    if not 200 <= response.status_code < 300:
        raise RuntimeError(
            f"Mailjet rejected the email with HTTP "
            f"{response.status_code}."
        )

    body = response.json()

    messages = body.get("Messages", [])

    if not messages or messages[0].get("Status") != "success":
        raise RuntimeError(
            "Mailjet did not accept the transactional email."
        )

    recipients = messages[0].get("To", [])

    if not recipients:
        return None

    message_id = recipients[0].get("MessageID")

    return str(message_id) if message_id is not None else None
