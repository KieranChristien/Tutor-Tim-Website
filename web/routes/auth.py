from datetime import datetime, timezone
from urllib.parse import urlsplit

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
from web.forms.auth import LoginForm, ReauthenticationForm, RegisterForm
from web.models.user import User
from web.security.rate_limits import authenticated_user_key, login_pair_key
from web.services.auth import (
    authenticate_user,
    verify_user_password, register_user, InvalidCredentialsError, UserLoginError, UserRegistrationError,
    UserAlreadyRegisteredError,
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

        # Clear pre-authentication session state.
        session.clear()

        # Establish a fresh authenticated session.
        login_user(user, fresh=True)

        current_app.logger.info(
            "User registration successful. user_id=%s identifier_type=%s",
            user.id,
            identifier_type,
        )

        return redirect(url_for("main.home"))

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
                actor_type=AuditActorType.USER,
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

            audit_log = AuditLog(
                actor_user_id=None,
                actor_type=AuditActorType.USER,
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

# TODO: Implement email/phone verification

@auth.route('/<int:user_id>/verify-credentials', methods=["GET", "POST"])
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
def verify_credentials(user_id: int):
    return ""

# TODO: Implement password resetting

@auth.route('/<int:user_id>/forgot-password', methods=["GET", "POST"])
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
def forgot_password(user_id: int):
    return ""


@auth.route('/<int:user_id>/password-reset', methods=["GET", "POST"])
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
def password_reset(user_id: int):
    return ""
