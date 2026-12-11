import hmac
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_limiter.util import get_remote_address
from flask_login import (
    confirm_login,
    current_user,
    fresh_login_required,
    login_user,
    login_required,
    logout_user,
)
from sqlalchemy import update

from web.extensions import (
    db,
    limiter,
    login_manager,
)
from web.models.audit_log import AuditActorType, AuditLog
from web.forms.auth import (
    ChangeEmailForm,
    ChangePasswordForm,
    ForgotPasswordForm,
    LoginForm,
    PasswordResetForm,
    ReauthenticationForm,
    RegisterForm,
    ResendVerificationForm,
    VerifyTokenForm,
)
from web.models.auth import AuthTokenPurpose, AuthToken
from web.models.user import User
from web.security.passwords import (
    hash_password,
    password_hash_fingerprint,
)
from web.security.rate_limits import (
    authenticated_user_key,
    identifier_fingerprint,
    login_pair_key,
    pending_verification_key,
)
from web.services.auth import (
    InvalidCredentialsError,
    UserAlreadyRegisteredError,
    UserLoginError,
    UserRegistrationError,
    authenticate_user,
    is_identifier_verified,
    register_user,
    verify_user_password,
)
from web.services.auth_notifications import (
    queue_email_change_notification,
    queue_email_recovery_notification,
    queue_password_reset_notification,
    queue_verification_notification, queue_password_changed_notification,
)
from web.services.auth_tokens import (
    InvalidAuthTokenError,
    consume_auth_token,
    inspect_auth_token,
    issue_auth_token,
)
from web.services.database import commit_session

auth = Blueprint('auth', __name__)


def _is_safe_url(target: str | None) -> bool:
    """Check whether a redirect target is a local path."""

    if (
            not target
            or not target.startswith("/")
            or target.startswith("//")
            or "\\" in target
            or any(ord(char) < 32 or ord(char) == 127 for char in target)
    ):
        return False

    parsed = urlsplit(target)

    return not parsed.scheme and not parsed.netloc


def _is_valid_email_change_token(
    token: AuthToken | None,
    user: User | None,
) -> bool:
    """Check that an email-change token refers to an eligible account."""

    return bool(
        token is not None
        and user is not None
        and token.purpose == AuthTokenPurpose.CHANGE_EMAIL
        and token.destination
        and token.destination != user.email
        and user.is_active
        and user.deleted_at is None
        and user.anonymized_at is None,
    )


def _is_valid_password_reset_token(
    token: AuthToken | None,
    user: User | None,
) -> bool:
    """
    Confirm that a password-reset token still refers
    to an eligible account and its currently verified email.
    """

    return bool(
        token is not None
        and user is not None
        and token.destination is not None
        and token.destination == user.email
        and user.email_verified_at is not None
        and user.is_active
        and user.deleted_at is None
        and user.anonymized_at is None,
    )


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return None

    user = db.session.get(User, user_id)

    if (
            user is None
            or not user.is_active
            or user.deleted_at is not None
            or user.anonymized_at is not None
    ):
        return None

    has_verified_identifier = (
        (
                user.email is not None
                and user.email_verified_at is not None
        )
        or
        (
                user.phone_number is not None
                and user.phone_verified_at is not None
        )
    )

    if not has_verified_identifier:
        return None

    stored_fingerprint = session.get(
        "_password_hash_fingerprint",
    )

    expected_fingerprint = password_hash_fingerprint(
        user.password_hash,
    )

    if (
            not isinstance(stored_fingerprint, str)
            or not hmac.compare_digest(
        stored_fingerprint,
        expected_fingerprint,
    )
    ):
        return None

    if user.password_reset_required_at is not None:
        return None

    stored_session_version = session.get(
        "_session_version",
    )

    if (
            type(stored_session_version) is not int
            or stored_session_version != user.session_version
    ):
        return None

    return user


@auth.route('/register', methods=["GET", "POST"])
@limiter.limit(
    "5 per hour; 20 per day",
    key_func=get_remote_address,
    methods=["POST"],
    override_defaults=False,
)
@limiter.limit(
    "3 per hour",
    key_func=login_pair_key,
    methods=["POST"],
    override_defaults=False,
)
def register():
    form = RegisterForm()

    if form.validate_on_submit():
        name = form.name.data
        email = form.email.data
        phone_number = form.phone_number.data
        password = form.password.data
        timezone = form.timezone.data

        identifier_type = "email" if email else "phone"

        try:
            user = register_user(
                name=name,
                email=email,
                phone_number=phone_number,
                password=password,
                timezone=timezone,
            )
        except UserAlreadyRegisteredError:
            current_app.logger.warning(
                "Registration failed. identifier_type=%s",
                identifier_type,
            )

            flash(
                "Unable to register with the supplied details.",
                "error",
            )

            return render_template("auth/register.html", form=form)
        except UserRegistrationError:
            current_app.logger.warning(
                "Registration failed. identifier_type=%s",
                identifier_type,
            )

            flash(
                "Unable to register with the supplied details.",
                "error",
            )

            return render_template("auth/register.html", form=form)

        if email:
            purpose = AuthTokenPurpose.VERIFY_EMAIL
            destination = email
            expires_in = current_app.config[
                "AUTH_TOKEN_TTLS"
            ][purpose.value]

        else:
            purpose = AuthTokenPurpose.VERIFY_PHONE
            destination = phone_number
            expires_in = current_app.config[
                "AUTH_TOKEN_TTLS"
            ][purpose.value]

        raw_token = issue_auth_token(
            user=user,
            purpose=purpose,
            destination=destination,
            expires_in=expires_in,
        )

        queue_verification_notification(
            user=user,
            purpose=purpose,
            destination=destination,
            raw_token=raw_token,
        )

        audit_log = AuditLog(
            actor_user_id=user.id,
            actor_type=AuditActorType.USER,
            action="auth.registration.succeeded",
            entity_type="user",
            entity_id=str(user.id),
            metadata_={
                "identifier_type": identifier_type,
            },
            ip_address=request.remote_addr,
            user_agent=request.user_agent.string[:500] or None,
        )

        db.session.add(audit_log)

        if not commit_session(
                error_message=None,
                debug_message=(
                        "Failed to commit successful registration and audit event."
                ),
        ):
            abort(500)

        session.clear()

        session["pending_verification_user_id"] = user.id

        session["pending_verification_purpose"] = purpose.value

        return redirect(
            url_for("auth.verification_pending"),
            code=303,
        )

    return render_template(
        "auth/register.html",
        form=form,
    )


@auth.route("/login", methods=["GET", "POST"])
@limiter.limit(
    "10 per minute; 30 per hour; 100 per day",
    key_func=get_remote_address,
    methods=["POST"],
    override_defaults=False,
)
@limiter.limit(
    "5 per 15 minutes; 20 per day",
    key_func=login_pair_key,
    methods=["POST"],
    deduct_when=lambda response: bool(
        getattr(g, "login_failed", False),
    ),
    override_defaults=False,
)
def login():
    g.login_failed = False

    form = LoginForm()

    if form.validate_on_submit():
        email = form.email.data
        phone_number = form.phone_number.data
        password = form.password.data

        identifier_type = "email" if email else "phone"

        try:
            user = authenticate_user(
                email=email,
                phone_number=phone_number,
                password=password,
            )
        except InvalidCredentialsError:
            g.login_failed = True
            current_app.logger.warning(
                "Login failed. identifier_type=%s",
                identifier_type,
            )

            flash(
                "Invalid email/phone number or password.",
                "error",
            )

            audit_log = AuditLog(
                actor_user_id=None,
                actor_type=AuditActorType.UNAUTHENTICATED,
                action="auth.login.failed",
                entity_type="login_identifier",
                entity_id=identifier_fingerprint(),
                metadata_={
                    "identifier_type": identifier_type,
                },
                ip_address=request.remote_addr,
                user_agent=request.user_agent.string[:500] or None,
            )

            db.session.add(audit_log)

            if not commit_session(
                    error_message=None,
                    debug_message="Failed to commit failed login and audit event.",
            ):
                abort(500)

            return render_template("auth/login.html", form=form)
        except UserLoginError:
            current_app.logger.warning(
                "Login failed. identifier_type=%s",
                identifier_type,
            )

            flash(
                "Error logging in.",
                "error",
            )

            return render_template("auth/login.html", form=form)

        if not is_identifier_verified(
                user,
                email=email,
                phone_number=phone_number,
        ):
            if (
                    phone_number
                    and not current_app.config.get(
                "PHONE_VERIFICATION_ENABLED",
                False,
            )
            ):
                flash(
                    "This phone number has not been verified. "
                    "Phone verification is temporarily unavailable. "
                    "Please sign in using an email-verified account.",
                    "warning",
                )

                return render_template(
                    "auth/login.html",
                    form=form,
                )

            session.clear()

            session["pending_verification_user_id"] = user.id

            session["pending_verification_purpose"] = (
                AuthTokenPurpose.VERIFY_EMAIL.value
                if email
                else AuthTokenPurpose.VERIFY_PHONE.value
            )

            flash(
                "You must verify the contact method you used before you can sign in.",
                "warning",
            )

            return redirect(
                url_for("auth.verification_pending"),
                code=303,
            )

        if bool(user.password_reset_required_at is not None):
            # Revoke existing reset tokens before issuing another.
            raw_token = issue_auth_token(
                user=user,
                purpose=AuthTokenPurpose.RESET_PASSWORD,
                destination=user.email,
                expires_in=current_app.config[
                    "AUTH_TOKEN_TTLS"
                ]["reset_password"],
            )

            queue_password_reset_notification(
                user=user,
                destination=user.email,
                raw_token=raw_token,
            )

            if not commit_session(
                    error_message=None,
                    debug_message="Failed to issue mandatory password reset.",
            ):
                abort(500)

            session.clear()

            flash(
                "Your account requires a password reset before you "
                "can sign in. Check your email for a reset link.",
                "warning",
            )

            return redirect(
                url_for("auth.login"),
                code=303,
            )

        # Record the successful login.
        user.last_login_at = datetime.now(timezone.utc)

        audit_log = AuditLog(
            actor_user_id=user.id,
            actor_type=AuditActorType.USER,
            action="auth.login.succeeded",
            entity_type="user",
            entity_id=str(user.id),
            metadata_={
                "identifier_type": identifier_type,
                "identifier_fingerprint": identifier_fingerprint(),
            },
            ip_address=request.remote_addr,
            user_agent=request.user_agent.string[:500] or None,
        )

        db.session.add(audit_log)

        if not commit_session(
                error_message=None,
                debug_message="Failed to commit successful login and audit event.",
        ):
            abort(500)

        # Clear pre-authentication session state.
        session.clear()

        # Establish a fresh authenticated session.
        login_user(user, fresh=True)

        session["_password_hash_fingerprint"] = (
            password_hash_fingerprint(user.password_hash)
        )

        session["_session_version"] = user.session_version

        current_app.logger.info(
            "User login successful. user_id=%s identifier_type=%s",
            user.id,
            identifier_type,
        )

        # Determine the post-login destination.
        next_page = request.args.get("next")

        if not next_page or not _is_safe_url(next_page):
            next_page = url_for("main.home")

        return redirect(next_page, code=303)

    return render_template(
        "auth/login.html",
        form=form,
        current_user=current_user,
    )


@auth.route("/reauthenticate", methods=["GET", "POST"])
@login_required
@limiter.limit(
    "10 per hour",
    key_func=get_remote_address,
    methods=["POST"],
    override_defaults=False,
)
@limiter.limit(
    "5 per 15 minutes; 20 per day",
    key_func=authenticated_user_key,
    methods=["POST"],
    deduct_when=lambda response: bool(
        getattr(g, "reauth_failed", False),
    ),
    override_defaults=False,
)
def reauthenticate():
    """Require the current user to verify their password again."""

    form = ReauthenticationForm()
    next_url = request.args.get("next")

    if form.validate_on_submit():

        # Verify the current user's password.
        if not verify_user_password(
                current_user,
                form.password.data,
        ):
            g.reauth_failed = True

            current_app.logger.warning(
                "Reauthentication failed. user_id=%s",
                current_user.id,
            )

            form.password.errors.append(
                "Incorrect password. Please try again.",
            )

            audit_log = AuditLog(
                actor_user_id=current_user.id,
                actor_type=AuditActorType.USER,
                action="auth.reauthentication.failed",
                entity_type="user",
                entity_id=str(current_user.id),
                metadata_={},
                ip_address=request.remote_addr,
                user_agent=request.user_agent.string[:500] or None,
            )

            db.session.add(audit_log)

            if not commit_session(
                    error_message=None,
                    debug_message=(
                            "Failed to commit failed reauthentication audit event."
                    ),
            ):
                abort(500)

        else:
            audit_log = AuditLog(
                actor_user_id=current_user.id,
                actor_type=AuditActorType.USER,
                action="auth.reauthentication.succeeded",
                entity_type="user",
                entity_id=str(current_user.id),
                metadata_={},
                ip_address=request.remote_addr,
                user_agent=request.user_agent.string[:500] or None,
            )

            db.session.add(audit_log)

            if not commit_session(
                    error_message=None,
                    debug_message=(
                            "Failed to commit successful reauthentication audit event."
                    ),
            ):
                abort(500)

            # Mark the existing authenticated session as fresh.
            confirm_login()

            current_app.logger.info(
                "User reauthenticated successfully. user_id=%s",
                current_user.id,
            )

            # Return to the originally requested page.
            if next_url and _is_safe_url(next_url):
                return redirect(next_url, code=303)

            return redirect(url_for("main.home"), code=303)

    return render_template(
        "auth/reauthenticate.html",
        form=form,
        next_url=next_url,
    )


@auth.route("/change-password", methods=["GET", "POST"])
@fresh_login_required
@limiter.limit(
    "10 per hour",
    key_func=get_remote_address,
    methods=["POST"],
    override_defaults=False,
)
@limiter.limit(
    "5 per 15 minutes; 20 per day",
    key_func=authenticated_user_key,
    methods=["POST"],
    deduct_when=lambda response: bool(
        getattr(g, "password_change_failed", False),
    ),
    override_defaults=False,
)
def change_password():
    """Allow an authenticated user to change their password."""

    g.password_change_failed = False

    form = ChangePasswordForm()

    if form.validate_on_submit():
        user = current_user._get_current_object()

        # --------------------------------------------------
        # Verify the existing password.
        # --------------------------------------------------

        if not verify_user_password(
                user,
                form.current_password.data,
        ):
            g.password_change_failed = True

            current_app.logger.warning(
                "Password change failed, incorrect password. user_id=%s",
                user.id,
            )

            form.current_password.errors.append(
                "Your current password is incorrect.",
            )

            db.session.add(
                AuditLog(
                    actor_user_id=user.id,
                    actor_type=AuditActorType.USER,
                    action="auth.password_change.failed",
                    entity_type="user",
                    entity_id=str(user.id),
                    metadata_={
                        "reason": "incorrect_current_password",
                    },
                    ip_address=request.remote_addr,
                    user_agent=request.user_agent.string[:500] or None,
                ),
            )

            if not commit_session(
                    error_message=None,
                    debug_message=(
                            "Failed to commit unsuccessful "
                            "password-change failure audit."
                    ),
            ):
                abort(500)

            return render_template(
                "auth/change_password.html",
                form=form,
            )

        now = datetime.now(timezone.utc)

        # --------------------------------------------------
        # Record the verified notification destination.
        # --------------------------------------------------

        notification_destination = (
            user.email
            if (
                    user.email
                    and user.email_verified_at is not None
            )
            else None
        )

        # --------------------------------------------------
        # Update the password.
        # --------------------------------------------------

        user.password_hash = hash_password(
            form.new_password.data,
        )

        new_fingerprint = password_hash_fingerprint(
            user.password_hash,
        )

        # Invalidate sessions on all other devices.
        user.session_version += 1

        # --------------------------------------------------
        # Revoke outstanding authentication tokens.
        # --------------------------------------------------

        db.session.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.used_at.is_(None),
                AuthToken.revoked_at.is_(None),
            )
            .values(
                revoked_at=now,
            ),
        )

        # --------------------------------------------------
        # Queue password change notification.
        # --------------------------------------------------

        if notification_destination is not None:
            queue_password_changed_notification(
                user=user,
                destination=notification_destination,
                changed_at=now,
            )

        # --------------------------------------------------
        # Record successful password change.
        # --------------------------------------------------

        db.session.add(
            AuditLog(
                actor_user_id=user.id,
                actor_type=AuditActorType.USER,
                action="auth.password_change.succeeded",
                entity_type="user",
                entity_id=str(user.id),
                metadata_={
                    "method": "authenticated_user",
                    "security_notification_queued": (
                            notification_destination is not None
                    ),
                },
                ip_address=request.remote_addr,
                user_agent=request.user_agent.string[:500] or None,
            ),
        )

        # --------------------------------------------------
        # Commit everything in one transaction.
        # --------------------------------------------------

        if not commit_session(
                success_message=(
                        "Your password has been changed successfully."
                ),
                error_message=(
                        "Unable to change your password. "
                        "Please try again."
                ),
                debug_message=(
                        "Failed to commit password change."
                ),
        ):
            return render_template(
                "auth/change_password.html",
                form=form,
            )

        # --------------------------------------------------
        # Keep the current authenticated session alive.
        # --------------------------------------------------

        session["_password_hash_fingerprint"] = new_fingerprint

        session["_session_version"] = user.session_version

        current_app.logger.info(
            "Password changed successfully. user_id=%s",
            user.id,
        )

        return redirect(
            url_for("auth.change_password"),
            code=303,
        )

    return render_template(
        "auth/change_password.html",
        form=form,
    )


@auth.route('/logout', methods=["POST"])
@login_required
@limiter.limit("10 per minute")
def logout():
    audit_log = AuditLog(
        actor_user_id=current_user.id,
        actor_type=AuditActorType.USER,
        action="auth.logout.succeeded",
        entity_type="user",
        entity_id=str(current_user.id),
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string[:500] or None,
    )

    db.session.add(audit_log)

    if not commit_session(
            error_message=None,
            debug_message="Failed to commit successful logout audit event.",
    ):
        abort(500)

    user_id = current_user.id

    logout_user()

    session.clear()

    current_app.logger.info(
        "User logged out. user_id=%s",
        user_id,
    )

    return redirect(url_for("main.home"), 303)


@auth.route("/verify-email", methods=["GET", "POST"])
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def verify_email():
    raw_token = request.values.get("token", "")

    form = VerifyTokenForm()

    if request.method == "GET":

        token = inspect_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.VERIFY_EMAIL,
        )

        if token is None:
            return render_template(
                "auth/status.html",
                title="Invalid verification link",
                message=(
                    "This verification link is invalid, "
                    "expired or has already been used."
                ),
            )

    elif form.validate_on_submit():

        try:
            token, user = consume_auth_token(
                raw_token=raw_token,
                purpose=AuthTokenPurpose.VERIFY_EMAIL,
            )

            # Ensure the token still refers to the user's
            # current email address.
            if (
                    token.destination is None
                    or token.destination != user.email
            ):
                raise InvalidAuthTokenError

            if (
                    not user.is_active
                    or bool(user.deleted_at is not None)
                    or bool(user.anonymized_at is not None)
            ):
                raise InvalidAuthTokenError

            user.email_verified_at = datetime.now(
                timezone.utc,
            )

            audit_log = AuditLog(
                actor_user_id=user.id,
                actor_type=AuditActorType.USER,
                action="auth.email.verified",
                entity_type="user",
                entity_id=str(user.id),
                metadata_={},
                ip_address=request.remote_addr,
                user_agent=(
                        request.user_agent.string[:500] or None
                ),
            )

            db.session.add(audit_log)

            if not commit_session(
                    error_message=None,
                    debug_message=(
                            "Failed to commit email verification."
                    ),
            ):
                abort(500)

            session.clear()

            flash(
                "Your email address has been verified. "
                "You can now log in.",
                "success",
            )

            return redirect(
                url_for("auth.login"),
                code=303,
            )

        except InvalidAuthTokenError:
            db.session.rollback()

            flash(
                "This verification link is invalid, "
                "expired or has already been used.",
                "error",
            )

            return render_template(
                "auth/status.html",
                title="Verification failed",
                message=(
                    "Please request a new verification link."
                ),
            )

    return render_template(
        "auth/verify_email.html",
        token=raw_token,
        form=form,
    )


@auth.route("/verify-phone", methods=["GET", "POST"])
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def verify_phone():
    if not current_app.config.get("PHONE_VERIFICATION_ENABLED", False):
        return render_template(
            "auth/status.html",
            title="Phone verification unavailable",
            message=(
                "Phone verification is temporarily unavailable. "
                "Please register using an email address."
            ),
        )

    raw_token = request.values.get("token", "")

    form = VerifyTokenForm()

    if request.method == "GET":

        token = inspect_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.VERIFY_PHONE,
        )

        if token is None:
            return render_template(
                "auth/status.html",
                title="Invalid verification link",
                message=(
                    "This verification link is invalid, "
                    "expired or has already been used."
                ),
            )

    elif form.validate_on_submit():

        try:
            token, user = consume_auth_token(
                raw_token=raw_token,
                purpose=AuthTokenPurpose.VERIFY_PHONE,
            )

            if (
                    token.destination is None
                    or token.destination != user.phone_number
            ):
                raise InvalidAuthTokenError

            if (
                    not user.is_active
                    or bool(user.deleted_at is not None)
                    or bool(user.anonymized_at is not None)
            ):
                raise InvalidAuthTokenError

            user.phone_verified_at = datetime.now(
                timezone.utc,
            )

            db.session.add(
                AuditLog(
                    actor_user_id=user.id,
                    actor_type=AuditActorType.USER,
                    action="auth.phone.verified",
                    entity_type="user",
                    entity_id=str(user.id),
                    metadata_={},
                    ip_address=request.remote_addr,
                    user_agent=(
                            request.user_agent.string[:500] or None
                    ),
                ),
            )

            if not commit_session(
                    error_message=None,
                    debug_message=(
                            "Failed to commit phone verification."
                    ),
            ):
                abort(500)

            session.clear()

            flash(
                "Your phone number has been verified. "
                "You can now log in.",
                "success",
            )

            return redirect(
                url_for("auth.login"),
                code=303,
            )

        except InvalidAuthTokenError:

            db.session.rollback()

            return render_template(
                "auth/status.html",
                title="Verification failed",
                message=(
                    "Please request a new verification message."
                ),
            )

    return render_template(
        "auth/verify_phone.html",
        token=raw_token,
        form=form,
    )


@auth.route(
    "/verification-pending",
    methods=["GET", "POST"],
)
@limiter.limit(
    "5 per hour",
    key_func=get_remote_address,
    methods=["POST"],
)
@limiter.limit(
    "3 per hour",
    key_func=pending_verification_key,
    methods=["POST"],
)
def verification_pending():
    user_id = session.get(
        "pending_verification_user_id",
    )

    purpose_value = session.get(
        "pending_verification_purpose",
    )

    if not user_id or not purpose_value:
        return redirect(
            url_for("auth.login"),
            code=303,
        )

    user = db.session.get(User, user_id)

    if user is None or not user.is_active:
        session.clear()

        return redirect(
            url_for("auth.login"),
            code=303,
        )

    try:
        purpose = AuthTokenPurpose(purpose_value)
    except ValueError:
        session.clear()
        return redirect(url_for("auth.login"), 303)

    if (
            purpose == AuthTokenPurpose.VERIFY_PHONE
            and not current_app.config.get("PHONE_VERIFICATION_ENABLED", False)
    ):
        session.clear()

        flash(
            "Phone verification is temporarily unavailable. "
            "Please use an email-verified account.",
            "warning",
        )

        return redirect(
            url_for("auth.login"),
            code=303,
        )

    if purpose == AuthTokenPurpose.VERIFY_EMAIL:
        destination = user.email
        verified = user.email_verified_at is not None

    elif purpose == AuthTokenPurpose.VERIFY_PHONE:
        destination = user.phone_number
        verified = user.phone_verified_at is not None

    else:
        session.clear()
        abort(400)

    if not destination:
        session.clear()
        return redirect(url_for("auth.login"), 303)

    if verified:
        session.clear()

        flash(
            "Your contact details have already been verified. "
            "Please log in.",
            "success",
        )

        return redirect(
            url_for("auth.login"),
            code=303,
        )

    form = ResendVerificationForm()

    if form.validate_on_submit():

        now = datetime.now(timezone.utc)

        # Avoid sending a new message every time the
        # form is submitted.
        recent_token = db.session.scalar(
            db.select(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.purpose == purpose,
                AuthToken.created_at >= (now - timedelta(minutes=2)),
            )
            .order_by(AuthToken.created_at.desc())
            .limit(1),
        )

        if recent_token is None:

            raw_token = issue_auth_token(
                user=user,
                purpose=purpose,
                destination=destination,
                expires_in=current_app.config[
                    "AUTH_TOKEN_TTLS"
                ][purpose.value],
            )

            queue_verification_notification(
                user=user,
                purpose=purpose,
                destination=destination,
                raw_token=raw_token,
            )

            db.session.add(
                AuditLog(
                    actor_user_id=None,
                    actor_type=AuditActorType.UNAUTHENTICATED,
                    action="auth.verification.resent",
                    entity_type="user",
                    entity_id=str(user.id),
                    metadata_={
                        "purpose": purpose.value,
                    },
                    ip_address=request.remote_addr,
                    user_agent=(
                            request.user_agent.string[:500] or None
                    ),
                ),
            )

            if not commit_session(
                    error_message=None,
                    debug_message=(
                            "Failed to queue verification notification."
                    ),
            ):
                abort(500)

        flash(
            "If a new verification message could be sent, "
            "it has been queued. Check your messages.",
            "success",
        )

        return redirect(
            url_for("auth.verification_pending"),
            code=303,
        )

    return render_template(
        "auth/verification_pending.html",
        form=form,
    )


@auth.route(
    "/account-recovery",
    methods=["GET", "POST"],
    endpoint="forgot_password",
)
@auth.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit(
    "5 per hour; 15 per day",
    key_func=get_remote_address,
    methods=["POST"],
    override_defaults=False,
)
@limiter.limit(
    "3 per hour",
    key_func=login_pair_key,
    methods=["POST"],
    override_defaults=False,
)
def forgot_password():
    """
    Request a password-reset email.

    The response must not disclose whether an account exists.
    """

    form = ForgotPasswordForm()

    recovery_mode = request.path == "/account-recovery"

    if form.validate_on_submit():

        email = form.email.data

        user = db.session.scalar(
            db.select(User).where(
                User.email == email,
            ),
        )

        eligible = (
            user is not None
            and user.email_verified_at is not None
            and user.is_active
            and user.deleted_at is None
            and user.anonymized_at is None
        )

        if eligible and user is not None:

            now = datetime.now(timezone.utc)

            # Prevent repeated requests from continuously
            # invalidating a previously issued reset link.
            recent_token = db.session.scalar(
                db.select(AuthToken.id)
                .where(
                    AuthToken.user_id == user.id,
                    AuthToken.purpose == AuthTokenPurpose.RESET_PASSWORD,
                    AuthToken.created_at >= (
                            now - timedelta(minutes=2)
                    ),
                    AuthToken.used_at.is_(None),
                    AuthToken.revoked_at.is_(None),
                    AuthToken.expires_at > now,
                )
                .limit(1),
            )

            if recent_token is None:

                raw_token = issue_auth_token(
                    user=user,
                    purpose=AuthTokenPurpose.RESET_PASSWORD,
                    destination=user.email,
                    expires_in=current_app.config[
                        "AUTH_TOKEN_TTLS"
                    ][AuthTokenPurpose.RESET_PASSWORD.value],
                )

                queue_password_reset_notification(
                    user=user,
                    destination=user.email,
                    raw_token=raw_token,
                )

                db.session.add(
                    AuditLog(
                        actor_user_id=None,
                        actor_type=AuditActorType.UNAUTHENTICATED,
                        action="auth.password_reset.requested",
                        entity_type="user",
                        entity_id=str(user.id),
                        metadata_={
                            "identifier_type": "email",
                            "purpose": AuthTokenPurpose.RESET_PASSWORD.value,
                        },
                        ip_address=request.remote_addr,
                        user_agent=(
                                request.user_agent.string[:500] or None
                        ),
                    ),
                )

                if not commit_session(
                        error_message=None,
                        debug_message=(
                                "Failed to queue password-reset notification."
                        ),
                ):
                    abort(500)

        # Always return the same response.
        return render_template(
            "auth/reset_request_sent.html",
        )

    return render_template(
        "auth/forgot_password.html",
        form=form,
        recovery_mode=recovery_mode,
    )


@auth.route(
    "/password-reset/<token>",
    methods=["GET", "POST"],
)
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
    override_defaults=False,
)
def password_reset(token: str):
    """
    Reset a user's password using a single-use token.

    GET inspects the token without consuming it.
    POST consumes it and updates the password atomically.
    """

    form = PasswordResetForm()

    # --------------------------------------------------
    # Inspect the token.
    # --------------------------------------------------

    inspected_token = inspect_auth_token(
        raw_token=token,
        purpose=AuthTokenPurpose.RESET_PASSWORD,
    )

    inspected_user = (
        inspected_token.user
        if inspected_token is not None
        else None
    )

    if not _is_valid_password_reset_token(
            inspected_token,
            inspected_user,
    ):
        response = current_app.make_response(
            render_template(
                "auth/status.html",
                title="Invalid password reset link",
                message=(
                    "This password reset link is invalid, "
                    "expired or has already been used. "
                    "Please request a new password reset link."
                ),
            ),
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    # --------------------------------------------------
    # Display the reset form.
    # --------------------------------------------------

    if request.method == "GET":
        response = current_app.make_response(
            render_template(
                "auth/reset_password.html",
                form=form,
                token=token,
            ),
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    # --------------------------------------------------
    # Validate the submitted password.
    # --------------------------------------------------

    if not form.validate_on_submit():
        response = current_app.make_response(
            render_template(
                "auth/reset_password.html",
                form=form,
                token=token,
            ),
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    # --------------------------------------------------
    # Consume the token and change the password.
    # --------------------------------------------------

    try:

        consumed_token, user = consume_auth_token(
            raw_token=token,
            purpose=AuthTokenPurpose.RESET_PASSWORD,
        )

        # Recheck all conditions while the token and user
        # rows are locked by consume_auth_token().
        if not _is_valid_password_reset_token(
                consumed_token,
                user,
        ):
            raise InvalidAuthTokenError

        now = datetime.now(timezone.utc)

        user.password_hash = hash_password(
            form.password.data,
        )

        # A successful password reset clears the mandatory reset flag.
        user.password_reset_required_at = None

        # Keep all previously issued sessions invalid after the reset.
        user.session_version += 1

        # Ensure the consumed token is flushed before
        # revoking the remaining outstanding tokens.
        db.session.flush()

        # Invalidate all outstanding authentication tokens
        # belonging to this user. This includes any old
        # password-reset or contact-change tokens.
        db.session.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.used_at.is_(None),
                AuthToken.revoked_at.is_(None),
            )
            .values(
                revoked_at=now,
            ),
        )

        db.session.add(
            AuditLog(
                actor_user_id=None,
                actor_type=AuditActorType.UNAUTHENTICATED,
                action="auth.password_reset.succeeded",
                entity_type="user",
                entity_id=str(user.id),
                metadata_={
                    "method": "email_token",
                },
                ip_address=request.remote_addr,
                user_agent=(
                        request.user_agent.string[:500] or None
                ),
            ),
        )

        if not commit_session(
                error_message=None,
                debug_message=(
                        "Failed to commit password reset."
                ),
        ):
            abort(500)

    except InvalidAuthTokenError:
        db.session.rollback()

        response = current_app.make_response(
            render_template(
                "auth/status.html",
                title="Password reset failed",
                message=(
                    "This password reset link is no longer valid. "
                    "Please request another one."
                ),
            ),
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    # --------------------------------------------------
    # Invalidate the browser's existing authentication.
    # Other devices will fail the password fingerprint
    # check in load_user().
    # --------------------------------------------------

    session.clear()

    flash(
        "Your password has been changed successfully. "
        "Please log in using your new password.",
        "success",
    )

    response = current_app.make_response(
        redirect(
            url_for("auth.login"),
            code=303,
        ),
    )

    response.headers["Cache-Control"] = "no-store"

    return response


@auth.route("/change-email", methods=["GET", "POST"])
@fresh_login_required
@limiter.limit(
    "5 per hour",
    key_func=get_remote_address,
    methods=["POST"],
    override_defaults=False,
)
@limiter.limit(
    "5 per 15 minutes; 20 per day",
    key_func=authenticated_user_key,
    methods=["POST"],
    deduct_when=lambda response: bool(
        getattr(g, "email_change_failed", False),
    ),
    override_defaults=False,
)
def change_email():
    """Request an email address change."""

    g.email_change_failed = False

    form = ChangeEmailForm()

    if form.validate_on_submit():
        user = current_user._get_current_object()

        if not verify_user_password(
                user,
                form.current_password.data,
        ):
            g.email_change_failed = True

            current_app.logger.warning(
                "Email change failed, incorrect password. user_id=%s",
                user.id,
            )

            form.current_password.errors.append(
                "Your current password is incorrect.",
            )

            db.session.add(
                AuditLog(
                    actor_user_id=user.id,
                    actor_type=AuditActorType.USER,
                    action="auth.email_change.failed",
                    entity_type="user",
                    entity_id=str(user.id),
                    metadata_={
                        "reason": "incorrect_current_password",
                    },
                    ip_address=request.remote_addr,
                    user_agent=request.user_agent.string[:500] or None,
                ),
            )

            if not commit_session(
                    error_message=None,
                    debug_message="Failed to record email-change failure audit.",
            ):
                abort(500)

            return render_template(
                "auth/change_email.html",
                form=form,
            )

        new_email = form.email.data

        # There is no reason to verify the existing address again.
        if new_email == current_user.email:
            form.email.errors.append(
                "This is already your current email address.",
            )

        else:
            # Check whether another account owns this address.
            existing_user = db.session.scalar(
                db.select(User.id).where(
                    User.email == new_email,
                    User.id != current_user.id,
                ),
            )

            if existing_user is not None:
                form.email.errors.append(
                    "This email address cannot be used.",
                )

            else:
                old_email = user.email

                # Issue the new-address confirmation token.
                confirmation_token = issue_auth_token(
                    user=user,
                    purpose=AuthTokenPurpose.CHANGE_EMAIL,
                    destination=new_email,
                    expires_in=current_app.config[
                        "AUTH_TOKEN_TTLS"
                    ][AuthTokenPurpose.CHANGE_EMAIL.value],
                )

                # Issue a separate recovery token for the original address.
                recovery_token = issue_auth_token(
                    user=user,
                    purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
                    destination=old_email,
                    expires_in=current_app.config[
                        "AUTH_TOKEN_TTLS"
                    ][AuthTokenPurpose.REVERT_EMAIL_CHANGE.value],
                )

                # Send confirmation to the new address.
                queue_email_change_notification(
                    user=user,
                    destination=new_email,
                    raw_token=confirmation_token,
                )

                # Send security notification to the original address.
                queue_email_recovery_notification(
                    user=user,
                    destination=old_email,
                    raw_token=recovery_token,
                    proposed_email=new_email,
                )

                db.session.add(
                    AuditLog(
                        actor_user_id=user.id,
                        actor_type=AuditActorType.USER,
                        action="auth.email_change.requested",
                        entity_type="user",
                        entity_id=str(user.id),
                        old_values={
                            "email": old_email,
                        },
                        new_values={
                            "email": new_email,
                        },
                        metadata_={
                            "method": "confirmed_email_change",
                            "recovery_notification_sent": True,
                        },
                        ip_address=request.remote_addr,
                        user_agent=request.user_agent.string[:500] or None,
                    ),
                )

                if not commit_session(
                        success_message=(
                                "Confirmation has been sent to your new email address. "
                                "A security notification has also been sent to your "
                                "current email address."
                        ),
                        error_message="Unable to request the email change.",
                        integrity_error_message="This email address cannot be used.",
                        debug_message="Failed to commit email-change request.",
                ):
                    return render_template(
                        "auth/change_email.html",
                        form=form,
                    )

                return redirect(
                    url_for("auth.change_email"),
                    code=303,
                )

    return render_template(
        "auth/change_email.html",
        form=form,
    )


@auth.route(
    "/confirm-email-change",
    methods=["GET", "POST"],
)
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def confirm_email_change():
    """
    Confirm ownership of a new email address.

    GET inspects the token without consuming it.
    POST consumes the token and applies the change.
    """

    raw_token = request.values.get("token", "")
    form = VerifyTokenForm()

    inspected_token = inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.CHANGE_EMAIL,
    )

    inspected_user = (
        inspected_token.user
        if inspected_token is not None
        else None
    )

    if not _is_valid_email_change_token(
            inspected_token,
            inspected_user,
    ):
        return render_template(
            "auth/status.html",
            title="Invalid email change link",
            message=(
                "This email-change link is invalid, expired "
                "or has already been used. Please request "
                "another email change."
            ),
        ), 400

    # Do not consume tokens on GET. Email security scanners
    # and link previews may automatically visit URLs.
    if request.method == "GET":
        response = current_app.make_response(
            render_template(
                "auth/confirm_email_change.html",
                form=form,
                token=raw_token,
            ),
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    if not form.validate_on_submit():
        return render_template(
            "auth/confirm_email_change.html",
            form=form,
            token=raw_token,
        )

    try:
        token, user = consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.CHANGE_EMAIL,
        )

        if not _is_valid_email_change_token(token, user):
            raise InvalidAuthTokenError

        new_email = token.destination

        # Recheck uniqueness while processing the token.
        # The database constraint remains authoritative.
        existing_user = db.session.scalar(
            db.select(User.id).where(
                User.email == new_email,
                User.id != user.id,
            ),
        )

        if existing_user is not None:
            raise InvalidAuthTokenError

        now = datetime.now(timezone.utc)

        user.email = new_email
        user.email_verified_at = now

        # Revoke every previously issued authenticated session.
        user.session_version += 1

        # An old verification link must not be able to
        # interfere with the newly verified address.
        db.session.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.purpose == AuthTokenPurpose.VERIFY_EMAIL,
                AuthToken.used_at.is_(None),
                AuthToken.revoked_at.is_(None),
            )
            .values(revoked_at=now),
        )

        db.session.add(
            AuditLog(
                actor_user_id=user.id,
                actor_type=AuditActorType.USER,
                action="auth.email_change.succeeded",
                entity_type="user",
                entity_id=str(user.id),
                metadata_={
                    "method": "email_token",
                },
                ip_address=request.remote_addr,
                user_agent=(
                        request.user_agent.string[:500] or None
                ),
            ),
        )

        if not commit_session(
                error_message=None,
                integrity_error_message=None,
                debug_message=(
                        "Failed to commit email address change."
                ),
        ):
            session.clear()

            return render_template(
                "auth/status.html",
                title="Email change unsuccessful",
                message=(
                    "Your email address could not be changed. "
                    "Please request another email change."
                ),
            ), 409

    except InvalidAuthTokenError:
        db.session.rollback()

        return render_template(
            "auth/status.html",
            title="Email change unsuccessful",
            message=(
                "This email-change link is no longer valid. "
                "Please request another one."
            ),
        ), 400

    current_app.logger.info(
        "Email address changed successfully. user_id=%s",
        user.id,
    )

    flash(
        "Your email address has been changed successfully.",
        "success",
    )

    return redirect(
        url_for("auth.login"),
        code=303,
    )


@auth.route(
    "/recover-email-change",
    methods=["GET", "POST"],
)
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def recover_email_change():
    raw_token = request.values.get("token", "")
    form = VerifyTokenForm()

    inspected = inspect_auth_token(
        raw_token=raw_token,
        purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
    )

    if inspected is None:
        abort(400)

    if request.method == "GET":
        response = current_app.make_response(
            render_template(
                "auth/recover_email_change.html",
                form=form,
                token=raw_token,
            ),
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    if not form.validate_on_submit():
        return render_template(
            "auth/recover_email_change.html",
            form=form,
            token=raw_token,
        )

    try:
        token, user = consume_auth_token(
            raw_token=raw_token,
            purpose=AuthTokenPurpose.REVERT_EMAIL_CHANGE,
        )

        if (
                token.destination is None
                or user.email == token.destination
                and bool(user.email_verified_at is None)
                or not user.is_active
                or bool(user.deleted_at is not None)
                or bool(user.anonymized_at is not None)
        ):
            raise InvalidAuthTokenError

        now = datetime.now(timezone.utc)
        original_email = token.destination
        current_email = user.email

        # Check that the original address has not been
        # assigned to another account.
        existing_user = db.session.scalar(
            db.select(User.id).where(
                User.email == original_email,
                User.id != user.id,
            ),
        )

        if existing_user is not None:
            raise InvalidAuthTokenError

        # Restore the original address.
        user.email = original_email
        user.email_verified_at = now

        # Invalidate outstanding contact-change tokens.
        db.session.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.purpose.in_([
                    AuthTokenPurpose.CHANGE_EMAIL,
                    AuthTokenPurpose.VERIFY_EMAIL,
                    AuthTokenPurpose.REVERT_EMAIL_CHANGE,
                ]),
                AuthToken.used_at.is_(None),
                AuthToken.revoked_at.is_(None),
            )
            .values(revoked_at=now),
        )

        # Immediately require a password reset.
        user.password_reset_required_at = now

        # Immediately revoke all existing sessions on every device.
        user.session_version += 1

        # Record the recovery event.
        db.session.add(
            AuditLog(
                actor_user_id=None,
                actor_type=AuditActorType.SYSTEM,
                action="auth.email_change.recovered",
                entity_type="user",
                entity_id=str(user.id),
                old_values={
                    "email": current_email,
                },
                new_values={
                    "email": original_email,
                },
                metadata_={
                    "password_reset_required": True,
                },
                ip_address=request.remote_addr,
                user_agent=request.user_agent.string[:500] or None,
            ),
        )

        # Issue a password-reset token.
        reset_token = issue_auth_token(
            user=user,
            purpose=AuthTokenPurpose.RESET_PASSWORD,
            destination=original_email,
            expires_in=current_app.config[
                "AUTH_TOKEN_TTLS"
            ]["reset_password"],
        )

        queue_password_reset_notification(
            user=user,
            destination=original_email,
            raw_token=reset_token,
        )

        if not commit_session(
                error_message=None,
                debug_message="Failed to commit account recovery.",
        ):
            abort(500)

    except InvalidAuthTokenError:
        db.session.rollback()
        abort(400)

    # Remove the currently authenticated session, if any.
    session.clear()

    flash(
        "Your original email address has been restored. "
        "You must reset your password before signing in.",
        "warning",
    )

    return redirect(
        url_for("auth.login"),
        code=303,
    )


@auth.route("/change-phone", methods=["GET", "POST"])
@fresh_login_required
def change_phone():
    """Display the phone-change availability status."""

    if not current_app.config.get(
            "PHONE_VERIFICATION_ENABLED",
            False,
    ):
        return render_template(
            "auth/status.html",
            title="Phone number changes unavailable",
            message=(
                "Phone number changes are temporarily unavailable. "
                "SMS verification has not yet been configured."
            ),
        ), 503

    # Do not accept or persist phone changes until an actual
    # SMS provider and delivery worker are implemented.
    return render_template(
        "auth/status.html",
        title="Phone number changes unavailable",
        message=(
            "Phone number changes are not yet available."
        ),
    ), 503
