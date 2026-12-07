from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
from uuid import uuid4

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    render_template,
    request,
    session,
    url_for,
    redirect, g,
)
from flask_limiter.util import get_remote_address
from flask_login import (
    confirm_login,
    current_user,
    login_user,
    login_required, logout_user,
)

from web.extensions import (
    db,
    limiter,
    login_manager,
)
from web.models.audit_log import AuditActorType, AuditLog
from web.forms.auth import LoginForm, ReauthenticationForm, RegisterForm, VerifyTokenForm, ResendVerificationForm
from web.models.auth import AuthTokenPurpose, AuthToken
from web.models.user import User
from web.security.rate_limits import authenticated_user_key, login_pair_key, identifier_fingerprint, \
    pending_verification_key
from web.services.auth import (
    authenticate_user,
    verify_user_password, register_user, InvalidCredentialsError, UserLoginError, UserRegistrationError,
    UserAlreadyRegisteredError, is_identifier_verified,
)
from web.services.auth_notifications import queue_verification_notification
from web.services.auth_tokens import issue_auth_token, InvalidAuthTokenError, consume_auth_token, inspect_auth_token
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


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return None

    user = db.session.get(User, user_id)

    if user is None:
        return None

    if not user.is_active:
        return None

    if user.deleted_at is not None:
        return None

    if user.anonymized_at is not None:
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
                debug_message="Failed to commit successful registration and audit event.",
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
        form=form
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
        getattr(g, "login_failed", False)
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
                entity_type="user",
                entity_id=None,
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

        # Record the successful login.
        user.last_login_at = datetime.now(timezone.utc)

        audit_log = AuditLog(
            actor_user_id=None,
            actor_type=AuditActorType.UNAUTHENTICATED,

            action="auth.login.failed",

            entity_type="authentication_attempt",
            entity_id=uuid4().hex,

            metadata_={
                "identifier_type": identifier_type,
                "identifier_fingerprint": identifier_fingerprint(),
                "reason": "invalid_credentials",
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
        getattr(g, "reauth_failed", False)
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
                "Incorrect password. Please try again."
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
                    debug_message="Failed to commit failed reauthentication audit event.",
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
                    debug_message="Failed to commit successful reauthentication audit event.",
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

    commit_session(
        error_message=None,
        debug_message="Failed to commit successful logout audit event.",
    )

    user_id = current_user.id

    logout_user()
    current_app.logger.info(
        "User logged out. user_id=%s",
        user_id,
    )

    return redirect(url_for('main.home'), 303)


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
                timezone.utc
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
                timezone.utc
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
                )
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
        "pending_verification_user_id"
    )

    purpose_value = session.get(
        "pending_verification_purpose"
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
            .limit(1)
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
                )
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


# TODO: Implement password resetting

@auth.route('/forgot-password', methods=["GET", "POST"])
@limiter.limit(
    "5 per hour; 15 per day",
    key_func=get_remote_address,
    methods=["POST"],
)
@limiter.limit(
    "3 per hour",
    key_func=login_pair_key,
    methods=["POST"],
)
def forgot_password():
    return ""


@auth.route('/password-reset', methods=["GET", "POST"])
@limiter.limit(
    "5 per hour; 15 per day",
    key_func=get_remote_address,
    methods=["POST"],
)
@limiter.limit(
    "3 per hour",
    key_func=login_pair_key,
    methods=["POST"],
)
def password_reset():
    return ""
