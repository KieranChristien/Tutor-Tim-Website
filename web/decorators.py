from flask import abort, current_app, request
from flask_login import current_user, fresh_login_required, login_required
from functools import wraps

from web.models.user import UserRole


def admin_required(func):
    """
    Require the currently authenticated user to be an administrator.

    :param func: The view function to decorate.
    :type func: function
    """

    @wraps(func)
    @login_required
    def decorated_view(*args, **kwargs):
        if current_user.role != UserRole.ADMIN:
            current_app.logger.warning(

                "Authorization denied: administrator privileges required. "
                "actor_user_id=%s actor_role=%s endpoint=%s",
                current_user.id,
                current_user.role,
                request.endpoint or func.__name__,
            )
            abort(403)

        return func(*args, **kwargs)

    return decorated_view


def fresh_admin_required(func):
    """
    Require the currently authenticated user to be a fresh administrator.

    :param func: The view function to decorate.
    :type func: function
    """

    @wraps(func)
    @fresh_login_required
    def decorated_view(*args, **kwargs):
        if current_user.role != UserRole.ADMIN:
            current_app.logger.warning(

                "Authorization denied: administrator privileges required. "
                "actor_user_id=%s actor_role=%s endpoint=%s",
                current_user.id,
                current_user.role,
                request.endpoint or func.__name__,
            )
            abort(403)

        return func(*args, **kwargs)

    return decorated_view


def self_or_admin_required(func):
    """
    Require the current user to be accessing their own account
    or to be an administrator.

    :param func: The view function to decorate.
    :type func: function
    """

    @wraps(func)
    @login_required
    def decorated_view(*args, **kwargs):
        user_id = kwargs.get("user_id")

        if user_id is None:
            current_app.logger.error(
                "Authorization decorator misconfigured: "
                "missing user_id route parameter. endpoint=%s",
                request.endpoint or func.__name__,
            )
            raise RuntimeError("self_or_admin_required requires a user_id route parameter.")

        if current_user.id != user_id and current_user.role != UserRole.ADMIN:
            current_app.logger.warning(
                "Authorization denied: user attempted to access "
                "another user's account. actor_user_id=%s "
                "target_user_id=%s endpoint=%s",
                current_user.id,
                user_id,
                request.endpoint or func.__name__,
            )
            abort(403)

        return func(*args, **kwargs)

    return decorated_view


def fresh_self_or_admin_required(func):
    """
    Require the current user to be accessing their own account
    or to be an administrator.

    :param func: The view function to decorate.
    :type func: function
    """

    @wraps(func)
    @fresh_login_required
    def decorated_view(*args, **kwargs):
        user_id = kwargs.get("user_id")

        if user_id is None:
            current_app.logger.error(
                "Authorization decorator misconfigured: "
                "missing user_id route parameter. endpoint=%s",
                request.endpoint or func.__name__,
            )
            raise RuntimeError("self_or_admin_required requires a user_id route parameter.")

        if current_user.id != user_id and current_user.role != UserRole.ADMIN:
            current_app.logger.warning(
                "Authorization denied: user attempted to access "
                "another user's account. actor_user_id=%s "
                "target_user_id=%s endpoint=%s",
                current_user.id,
                user_id,
                request.endpoint or func.__name__,
            )
            abort(403)

        return func(*args, **kwargs)

    return decorated_view
