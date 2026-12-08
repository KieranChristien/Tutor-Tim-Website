import html
import uuid
from urllib.parse import quote, urlencode

from cryptography.fernet import Fernet

from flask import current_app

from web.extensions import db
from web.models.notification import (
    Notification,
    NotificationChannel,
)
from web.models.auth import AuthTokenPurpose
from web.services.mailjet_api import send_transactional_email


def queue_password_reset_notification(
        *,
        user,
        destination: str,
        raw_token: str,
) -> Notification:
    """
    Queue an encrypted password-reset email.
    """

    key = current_app.config[
        "AUTH_NOTIFICATION_FERNET_KEY"
    ]

    encrypted_token = Fernet(
        key.encode("ascii")
    ).encrypt(
        raw_token.encode("ascii")
    ).decode("ascii")

    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.EMAIL,
        recipient=destination,
        template_key="auth.password_reset",
        payload={
            "purpose": AuthTokenPurpose.RESET_PASSWORD.value,
            "encrypted_token": encrypted_token,
        },
        idempotency_key=(
            f"auth-password-reset-{uuid.uuid4().hex}"
        ),
    )

    db.session.add(notification)
    db.session.flush()

    return notification


def queue_verification_notification(
        *,
        user,
        purpose: AuthTokenPurpose,
        destination: str,
        raw_token: str,
) -> Notification:
    """Queue an encrypted verification token for delivery."""

    key = current_app.config[
        "AUTH_NOTIFICATION_FERNET_KEY"
    ]

    encrypted_token = Fernet(
        key.encode("ascii")
    ).encrypt(
        raw_token.encode("ascii")
    ).decode("ascii")

    if purpose == AuthTokenPurpose.VERIFY_EMAIL:
        channel = NotificationChannel.EMAIL
        template_key = "auth.verify_email"

    elif purpose == AuthTokenPurpose.VERIFY_PHONE:
        channel = NotificationChannel.SMS
        template_key = "auth.verify_phone"

    else:
        raise ValueError(
            "Unsupported verification token purpose."
        )

    notification = Notification(
        user_id=user.id,
        channel=channel,
        recipient=destination,
        template_key=template_key,
        payload={
            "purpose": purpose.value,
            "encrypted_token": encrypted_token,
        },
        idempotency_key=(
            f"auth-verification-{uuid.uuid4().hex}"
        ),
    )

    db.session.add(notification)
    db.session.flush()

    return notification


def handle_auth_email_notification(notification) -> str | None:
    """
    Deliver supported authentication emails.

    Returns the provider message ID when available.
    """

    if notification.channel != NotificationChannel.EMAIL:
        raise ValueError(
            "This handler only supports email notifications."
        )

    payload = notification.payload or {}

    encrypted_token = payload.get("encrypted_token")

    if not isinstance(encrypted_token, str):
        raise ValueError(
            "Authentication notification has no encrypted token."
        )

    key = current_app.config[
        "AUTH_NOTIFICATION_FERNET_KEY"
    ]

    raw_token = Fernet(
        key.encode("ascii")
    ).decrypt(
        encrypted_token.encode("ascii")
    ).decode("ascii")

    base_url = current_app.config.get("PUBLIC_BASE_URL")

    if not base_url:
        raise RuntimeError(
            "PUBLIC_BASE_URL must be configured for email delivery."
        )

    base_url = base_url.rstrip("/")

    if notification.template_key == "auth.password_reset":

        endpoint = (
                "/password-reset/"
                + quote(raw_token, safe="")
        )

        subject = "Reset your Tutor Tim password"

        text_part = (
            "We received a request to reset your Tutor Tim password.\n\n"
            "Use the following link to choose a new password:\n\n"
            f"{base_url}{endpoint}\n\n"
            "This link expires in 30 minutes and can only be used once.\n\n"
            "If you did not request this change, you can safely ignore "
            "this email."
        )

        html_part = f"""
        <!doctype html>
        <html lang="en">
        <body>
            <h1>Reset your password</h1>

            <p>
                We received a request to reset your
                Tutor Tim password.
            </p>

            <p>
                Select the link below to choose a new password.
            </p>

            <p>
                <a href="{html.escape(base_url + endpoint, quote=True)}">
                    Reset my password
                </a>
            </p>

            <p>
                This link expires in 30 minutes and can only
                be used once.
            </p>

            <p>
                If you did not request this change,
                you can safely ignore this email.
            </p>
        </body>
        </html>
        """

    elif notification.template_key == "auth.verify_email":

        endpoint = (
                "/verify-email?"
                + urlencode({"token": raw_token})
        )

        subject = "Verify your Tutor Tim email address"

        text_part = (
            "Please verify your Tutor Tim email address.\n\n"
            f"{base_url}{endpoint}\n\n"
            "If you did not create this account, ignore this email."
        )

        html_part = f"""
        <!doctype html>
        <html lang="en">
        <body>
            <h1>Verify your email address</h1>

            <p>
                Please confirm that you control this email address.
            </p>

            <p>
                <a href="{html.escape(base_url + endpoint, quote=True)}">
                    Verify email address
                </a>
            </p>
        </body>
        </html>
        """

    else:
        raise ValueError(
            f"Unsupported authentication notification: "
            f"{notification.template_key!r}"
        )

    message_id = send_transactional_email(
        recipient=notification.recipient,
        subject=subject,
        text_part=text_part,
        html_part=html_part,
    )

    # Remove the encrypted recovery token once delivery succeeds.
    notification.payload = {
        "purpose": payload.get("purpose"),
        "delivered": True,
    }

    return message_id
