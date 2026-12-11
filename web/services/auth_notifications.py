import html
import uuid
from datetime import datetime
from urllib.parse import quote, urlencode

from cryptography.fernet import Fernet

from flask import current_app

from web.extensions import db
from web.models.notification import (
    AuthNotificationTemplate,
    Notification,
    NotificationChannel,
)
from web.models.auth import AuthTokenPurpose
from web.services.mailjet_api import send_transactional_email


def _render_auth_email(
    *,
    eyebrow: str,
    heading: str,
    intro: str,
    button_label: str,
    action_url: str,
    note: str,
    footer_message: str,
) -> str:
    """Render a branded, email-client-friendly authentication email."""

    safe_eyebrow = html.escape(eyebrow)
    safe_heading = html.escape(heading)
    safe_intro = html.escape(intro)
    safe_button = html.escape(button_label)
    safe_url = html.escape(action_url, quote=True)
    safe_note = html.escape(note)
    safe_footer = html.escape(footer_message)

    return f"""\
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{safe_heading}</title>
</head>
<body style="
    margin: 0;
    padding: 0;
    background-color: #fbf7f0;
    color: #1e2a26;
    font-family: 'Inter', Arial, sans-serif;
">
    <table role="presentation" width="100%" cellpadding="0"
           cellspacing="0" border="0" bgcolor="#fbf7f0"
           style="background-color: #fbf7f0; width: 100%;">
        <tr>
            <td align="center" style="padding: 36px 16px 24px;">

                <table role="presentation" width="600"
                       cellpadding="0" cellspacing="0" border="0"
                       style="width: 100%; max-width: 600px;">

                    <!-- Brand -->
                    <tr>
                        <td align="center" style="padding-bottom: 24px;">
                            <table role="presentation" cellpadding="0"
                                   cellspacing="0" border="0">
                                <tr>
                                    <td width="42" height="42"
                                        align="center" valign="middle"
                                        bgcolor="#2f4a3f"
                                        style="
                                            background-color: #2f4a3f;
                                            border-radius: 50%;
                                            color: #fbf7f0;
                                            font-family: Georgia, serif;
                                            font-size: 15px;
                                        ">
                                        <strong>TT</strong>
                                    </td>
                                    <td style="padding-left: 12px;">
                                        <p style="
                                            margin: 0;
                                            color: #23382f;
                                            font-family: Georgia, serif;
                                            font-size: 19px;
                                            line-height: 1.2;
                                        ">Tutor Tim</p>
                                        <p style="
                                            margin: 4px 0 0;
                                            color: #4a5751;
                                            font-family: Arial, sans-serif;
                                            font-size: 9px;
                                            letter-spacing: 0.14em;
                                            text-transform: uppercase;
                                        ">Strategic English coaching</p>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <!-- Email card -->
                    <tr>
                        <td bgcolor="#fffdfa"
                            style="
                                background-color: #fffdfa;
                                border: 1px solid #ddd3c4;
                                border-radius: 18px;
                                padding: 36px 32px 30px;
                            ">

                            <p style="
                                margin: 0 0 12px;
                                color: #c4704f;
                                font-family: Arial, sans-serif;
                                font-size: 11px;
                                font-weight: 600;
                                letter-spacing: 0.16em;
                                text-transform: uppercase;
                            ">{safe_eyebrow}</p>

                            <h1 style="
                                margin: 0 0 18px;
                                color: #23382f;
                                font-family: 'Fraunces', Georgia, serif;
                                font-size: 30px;
                                font-weight: 500;
                                line-height: 1.15;
                                letter-spacing: -0.02em;
                            ">{safe_heading}</h1>

                            <p style="
                                margin: 0;
                                color: #4a5751;
                                font-family: 'Inter', Arial, sans-serif;
                                font-size: 15px;
                                line-height: 1.7;
                            ">{safe_intro}</p>

                            <!-- Call-to-action button -->
                            <table role="presentation"
                                   align="center"
                                   cellpadding="0"
                                   cellspacing="0"
                                   border="0"
                                   style="margin: 28px auto 24px;">
                                <tr>
                                    <td align="center"
                                        bgcolor="#2f4a3f"
                                        style="
                                            background-color: #2f4a3f;
                                            border: 1px solid #2f4a3f;
                                            border-radius: 999px;
                                            mso-padding-alt: 14px 26px;
                                        ">
                                        <a href="{safe_url}"
                                           style="
                                               display: inline-block;
                                               padding: 14px 26px;
                                               border: 1px solid #2f4a3f;
                                               border-radius: 999px;
                                               color: #fffdfa;
                                               font-family: 'Inter', Arial, sans-serif;
                                               font-size: 15px;
                                               font-weight: 600;
                                               line-height: 20px;
                                               text-align: center;
                                               text-decoration: none;
                                           ">{safe_button}</a>
                                    </td>
                                </tr>
                            </table>

                            <p style="
                                margin: 0;
                                color: #4a5751;
                                font-family: 'Inter', Arial, sans-serif;
                                font-size: 13px;
                                line-height: 1.6;
                                text-align: center;
                            ">{safe_note}</p>

                            <!-- Fallback link -->
                            <table role="presentation" width="100%"
                                   cellpadding="0" cellspacing="0"
                                   border="0"
                                   style="
                                       margin-top: 26px;
                                       border-top: 1px solid #ddd3c4;
                                   ">
                                <tr>
                                    <td style="padding-top: 18px;">
                                        <p style="
                                            margin: 0 0 7px;
                                            color: #4a5751;
                                            font-family: Arial, sans-serif;
                                            font-size: 12px;
                                            line-height: 1.5;
                                        ">
                                            Button not working? Copy and
                                            paste this link into your browser:
                                        </p>
                                        <p style="
                                            margin: 0;
                                            font-family: Arial, sans-serif;
                                            font-size: 12px;
                                            line-height: 1.5;
                                            overflow-wrap: anywhere;
                                            word-break: break-word;
                                        ">
                                            <a href="{safe_url}"
                                               style="
                                                   color: #2f4a3f;
                                                   text-decoration: underline;
                                               ">{safe_url}</a>
                                        </p>
                                    </td>
                                </tr>
                            </table>

                        </td>
                    </tr>

                    <!-- Footer -->
                    <tr>
                        <td align="center"
                            style="padding: 22px 20px 0;">
                            <p style="
                                margin: 0 0 7px;
                                color: #4a5751;
                                font-family: Arial, sans-serif;
                                font-size: 12px;
                                line-height: 1.5;
                            ">{safe_footer}</p>

                            <p style="
                                margin: 0;
                                color: #7d9a83;
                                font-family: Arial, sans-serif;
                                font-size: 11px;
                                line-height: 1.5;
                            ">
                                Tutor Tim · Strategic English coaching
                            </p>
                        </td>
                    </tr>

                </table>
            </td>
        </tr>
    </table>
</body>
</html>
"""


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
        key.encode("ascii"),
    ).encrypt(
        raw_token.encode("ascii"),
    ).decode("ascii")

    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.EMAIL,
        recipient=destination,
        template_key=AuthNotificationTemplate.PASSWORD_RESET.value,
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


def queue_password_changed_notification(
    *,
    user,
    destination: str,
    changed_at: datetime,
) -> Notification:
    """
    Queue a security notification after an authenticated
    password change.
    """

    if (
            not user.email
            or user.email_verified_at is None
            or destination != user.email
    ):
        raise ValueError(
            "A verified account email address is required.",
        )

    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.EMAIL,
        recipient=destination,
        template_key=AuthNotificationTemplate.PASSWORD_CHANGE_ALERT.value,
        payload={
            "changed_at": changed_at.isoformat(),
        },
        idempotency_key=(
            f"auth-password-changed-{uuid.uuid4().hex}"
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
        key.encode("ascii"),
    ).encrypt(
        raw_token.encode("ascii"),
    ).decode("ascii")

    if purpose == AuthTokenPurpose.VERIFY_EMAIL:
        channel = NotificationChannel.EMAIL
        template = AuthNotificationTemplate.EMAIL_VERIFICATION

    elif purpose == AuthTokenPurpose.VERIFY_PHONE:
        channel = NotificationChannel.SMS
        template = AuthNotificationTemplate.PHONE_VERIFICATION

    else:
        raise ValueError(
            "Unsupported verification token purpose.",
        )

    notification = Notification(
        user_id=user.id,
        channel=channel,
        recipient=destination,
        template_key=template.value,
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


def queue_email_change_notification(
    *,
    user,
    destination: str,
    raw_token: str,
) -> Notification:
    """Queue an encrypted email-change confirmation."""

    key = current_app.config[
        "AUTH_NOTIFICATION_FERNET_KEY"
    ]

    encrypted_token = Fernet(
        key.encode("ascii"),
    ).encrypt(
        raw_token.encode("ascii"),
    ).decode("ascii")

    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.EMAIL,
        recipient=destination,
        template_key=AuthNotificationTemplate.EMAIL_CHANGE_CONFIRMATION.value,
        payload={
            "purpose": AuthTokenPurpose.CHANGE_EMAIL.value,
            "encrypted_token": encrypted_token,
        },
        idempotency_key=(
            f"auth-change-email-{uuid.uuid4().hex}"
        ),
    )

    db.session.add(notification)
    db.session.flush()

    return notification


def queue_email_recovery_notification(
    *,
    user,
    destination: str,
    raw_token: str,
    proposed_email: str,
) -> Notification:
    """Queue an encrypted email-change recovery notification."""

    key = current_app.config[
        "AUTH_NOTIFICATION_FERNET_KEY"
    ]

    encrypted_token = Fernet(
        key.encode("ascii"),
    ).encrypt(
        raw_token.encode("ascii"),
    ).decode("ascii")

    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.EMAIL,
        recipient=destination,
        template_key=AuthNotificationTemplate.EMAIL_CHANGE_RECOVERY.value,
        payload={
            "purpose": AuthTokenPurpose.REVERT_EMAIL_CHANGE.value,
            "encrypted_token": encrypted_token,
            "proposed_email": proposed_email,
        },
        idempotency_key=(
            f"auth-email-recovery-{uuid.uuid4().hex}"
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
            "This handler only supports email notifications.",
        )

    try:
        template = AuthNotificationTemplate(
            notification.template_key,
        )

    except ValueError as exc:
        raise ValueError(
            "Unsupported authentication notification template: "
            f"{notification.template_key!r}",
        ) from exc

    payload = notification.payload or {}

    # --------------------------------------------------
    # Password-change security notification
    # --------------------------------------------------

    if template == AuthNotificationTemplate.PASSWORD_CHANGE_ALERT:

        base_url = current_app.config.get("PUBLIC_BASE_URL")

        if not base_url:
            raise RuntimeError(
                "PUBLIC_BASE_URL must be configured for email delivery.",
            )

        base_url = base_url.rstrip("/")

        changed_at = payload.get("changed_at")

        if not isinstance(changed_at, str) or not changed_at:
            raise ValueError(
                "Password-change notification has no change timestamp.",
            )

        changed_at_display = (
            changed_at
            .replace("T", " ", 1)
            .replace("+00:00", " UTC")
        )

        reset_url = f"{base_url}/forgot-password"

        subject = "Your Tutor Tim password was changed"

        text_part = (
            "Your Tutor Tim account password was changed.\n\n"
            f"Change recorded at: {changed_at_display}\n\n"
            "If you made this change, no further action is necessary.\n\n"
            "If you did not change your password, "
            "you should secure your account immediately.\n\n"
            "Use the following link to request a password reset:\n\n"
            f"{reset_url}\n\n"
            "You will be asked to verify your email address "
            "before choosing a new password.\n\n"
            "Do not share your password or verification links with anyone."
        )

        html_part = _render_auth_email(
            eyebrow="Account security",
            heading="Your password was changed",
            intro=(
                "The password associated with your Tutor Tim "
                "account was successfully changed."
            ),
            button_label="Request a password reset",
            action_url=reset_url,
            note=(
                f"Change recorded at: {changed_at_display}. "
                "If you made this change, no action is necessary."
            ),
            footer_message=(
                "If you did not make this change, use the button "
                "above to request a password reset using your verified "
                "email address. Once you have reset your password, "
                "sign in again."
            ),
        )

        message_id = send_transactional_email(
            recipient=notification.recipient,
            subject=subject,
            text_part=text_part,
            html_part=html_part,
        )

        # There is no token to retain after delivery.
        notification.payload = {
            "delivered": True,
            "changed_at": changed_at,
        }

        return message_id

    encrypted_token = payload.get("encrypted_token")

    if not isinstance(encrypted_token, str):
        raise ValueError(
            "Authentication notification has no encrypted token.",
        )

    key = current_app.config[
        "AUTH_NOTIFICATION_FERNET_KEY"
    ]

    raw_token = Fernet(
        key.encode("ascii"),
    ).decrypt(
        encrypted_token.encode("ascii"),
    ).decode("ascii")

    base_url = current_app.config.get("PUBLIC_BASE_URL")

    if not base_url:
        raise RuntimeError(
            "PUBLIC_BASE_URL must be configured for email delivery.",
        )

    base_url = base_url.rstrip("/")

    if template == AuthNotificationTemplate.PASSWORD_RESET:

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

        html_part = _render_auth_email(
            eyebrow="Account security",
            heading="Reset your password",
            intro=(
                "We received a request to reset your Tutor Tim password. "
                "Select the button below to choose a new password."
            ),
            button_label="Reset my password",
            action_url=base_url + endpoint,
            note="This link expires in 30 minutes and can only be used once.",
            footer_message=(
                "If you did not request this change, "
                "you can safely ignore this email."
            ),
        )

    elif template == AuthNotificationTemplate.EMAIL_VERIFICATION:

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

        html_part = _render_auth_email(
            eyebrow="Email verification",
            heading="Verify your email address",
            intro=(
                "Please confirm that you control this email address "
                "by selecting the button below."
            ),
            button_label="Verify email address",
            action_url=base_url + endpoint,
            note=(
                "Verifying your email helps keep your Tutor Tim account secure."
            ),
            footer_message=(
                "If you did not create this account, "
                "you can safely ignore this email."
            ),
        )


    elif template == AuthNotificationTemplate.EMAIL_CHANGE_CONFIRMATION:

        endpoint = (
            "/confirm-email-change?"
            + urlencode({"token": raw_token})
        )

        subject = "Confirm your new Tutor Tim email address"

        text_part = (
            "We received a request to change your Tutor Tim "
            "email address.\n\n"
            "Confirm your new email address using this link:\n\n"
            f"{base_url}{endpoint}\n\n"
            "This link expires in 30 minutes and can only "
            "be used once.\n\n"
            "Your existing email address will remain on "
            "your account until the new address is verified.\n\n"
            "If you did not request this change, ignore "
            "this email."
        )

        html_part = _render_auth_email(
            eyebrow="Account details",
            heading="Confirm your new email address",
            intro=(
                "You requested to change the email address "
                "associated with your Tutor Tim account."
            ),
            button_label="Confirm email address",
            action_url=base_url + endpoint,
            note=(
                "This link expires in 30 minutes and "
                "can only be used once."
            ),
            footer_message=(
                "If you did not request this change, "
                "you can safely ignore this email. "
                "Your existing address has not been changed."
            ),
        )

    elif template == AuthNotificationTemplate.EMAIL_CHANGE_RECOVERY:

        endpoint = (
            "/recover-email-change?"
            + urlencode({"token": raw_token})
        )

        proposed_email = payload.get("proposed_email", "")

        subject = "Important: Email address change requested"

        text_part = (
            "A request was made to change your Tutor Tim "
            "account email address.\n\n"
            f"Proposed new address: {proposed_email}\n\n"
            "If you made this request, no action is necessary.\n\n"
            "If you did not make this request, use the recovery "
            "link below to cancel or reverse the change:\n\n"
            f"{base_url}{endpoint}\n\n"
            "This recovery link expires in 24 hours.\n\n"
            "If the change has already been completed, using "
            "the link will restore your previous email address "
            "and require a password reset."
        )

        html_part = _render_auth_email(
            eyebrow="Account security alert",
            heading="An email change was requested",
            intro=(
                "Someone requested a change to your Tutor Tim "
                "account email address."
            ),
            button_label="Cancel or reverse this change",
            action_url=base_url + endpoint,
            note=(
                f"Proposed address: {proposed_email}. "
                "If you did not request this change, act immediately."
            ),
            footer_message=(
                "Your original email address remains your "
                "recovery contact. This link expires in 24 hours."
            ),
        )

    else:
        raise ValueError(
            f"Unsupported authentication notification: "
            f"{notification.template_key!r}",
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


def handle_auth_sms_notification(notification) -> str | None:
    """
    Reject SMS delivery until a real SMS provider is configured.

    Phone verification is deliberately disabled in application
    configuration. SMS notifications must not be sent through
    the email delivery adapter.
    """

    if notification.channel != NotificationChannel.SMS:
        raise ValueError(
            "This handler only supports SMS notifications.",
        )

    raise RuntimeError(
        "SMS delivery is not implemented. Configure an SMS provider "
        "before queuing SMS notifications.",
    )
