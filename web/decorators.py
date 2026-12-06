from flask import current_app, flash
from flask_login import current_user, fresh_login_required
from functools import wraps

from web.extensions import login_manager
from web.models.user import UserRole


def admin_required(func):
    """
    Require the currently authenticated user to be an administrator.

    :param func: The view function to decorate.
    :type func: function
    """

    @wraps(func)
    @fresh_login_required
    def decorated_view(*args, **kwargs):
        if not current_user.role == UserRole.ADMIN:
            flash("Only administrators can access this page.", "error")
            return login_manager.unauthorized()

        return func(*args, **kwargs)

    return decorated_view


def self_or_admin_required(func):
    """
    Require the current user to be accessing their own account or to be an administrator.

    :param func: The view function to decorate.
    :type func: function
    """

    @wraps(func)
    @fresh_login_required
    def decorated_view(*args, **kwargs):
        user_id = kwargs.get("user_id")

        if user_id is None:
            current_app.logger.error(
                "self_or_owner_required used on a route without user_id: %s",
                func.__name__,
            )
            return login_manager.unauthorized()

        if current_user.id != user_id and not current_user.role == UserRole.ADMIN:
            flash("Cannot access account that isn't yours.", "error")
            return login_manager.unauthorized()

        return func(*args, **kwargs)

    return decorated_view
