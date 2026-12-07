import uuid

from cryptography.fernet import Fernet

from flask import current_app

from web.extensions import db
from web.models.notification import (
    Notification,
    NotificationChannel,
)
from web.models.auth import AuthTokenPurpose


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
