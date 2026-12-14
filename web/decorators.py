from flask import Response, abort, after_this_request, current_app, request
from flask_login import current_user, fresh_login_required, login_required
from functools import wraps

from web.models.user import UserRole


def user_role_required(*allowed_roles: UserRole, fresh: bool = False):
    """
    Require the authenticated user to have one of the specified roles.

    Args:
        *allowed_roles: One or more UserRole values permitted to access
            the decorated view.
        fresh: Whether the user must have a fresh authenticated session.

    Example:
        @user_role_required(UserRole.ADMIN)
        @user_role_required(UserRole.ADMIN, fresh=True)
        @user_role_required(UserRole.ADMIN, UserRole.STUDENT)
    """

    if not allowed_roles:
        raise ValueError("At least one allowed role must be specified.")

    # Normalise strings and enum values into UserRole instances.
    try:
        allowed_roles = frozenset(
            UserRole(role) for role in allowed_roles
        )
    except ValueError as exc:
        raise ValueError("An invalid user role was specified.") from exc

    def decorator(func):
        @wraps(func)
        def decorated_view(*args, **kwargs):
            if current_user.role not in allowed_roles:
                current_app.logger.warning(
                    "Authorization denied: insufficient role privileges. "
                    "actor_user_id=%s actor_role=%s allowed_roles=%s "
                    "endpoint=%s",
                    current_user.id,
                    current_user.role,
                    sorted(role.value for role in allowed_roles),
                    request.endpoint or func.__name__,
                )
                abort(403)

            return func(*args, **kwargs)

        # Apply authentication outside the role check so anonymous
        # users are redirected to login before their role is inspected.
        authentication_required = (
            fresh_login_required if fresh else login_required
        )

        return authentication_required(decorated_view)

    return decorator


def self_or_user_role_required(*allowed_roles: UserRole, fresh: bool = False):
    """
    Require the authenticated user to own the requested resource
    or have one of the specified roles.

    Args:
        *allowed_roles: One or more UserRole values permitted to access
            the decorated view, in addition to the resource owner.
        fresh: Whether the user must have a fresh authenticated session.

    Example:
        @self_or_user_role_required(UserRole.ADMIN)
        @self_or_user_role_required(UserRole.ADMIN, fresh=True)
        @self_or_user_role_required(UserRole.ADMIN, UserRole.STUDENT)
    """

    if not allowed_roles:
        raise ValueError("At least one allowed role must be specified.")

    # Normalise strings and enum values into UserRole instances.
    try:
        allowed_roles = frozenset(
            UserRole(role) for role in allowed_roles
        )
    except ValueError as exc:
        raise ValueError("An invalid user role was specified.") from exc

    def decorator(func):
        @wraps(func)
        def decorated_view(*args, **kwargs):
            user_id = kwargs.get("user_id")
            if user_id is None:
                current_app.logger.error(
                    "Authorization decorator misconfigured: "
                    "missing user_id route parameter. endpoint=%s",
                    request.endpoint or func.__name__,
                )
                raise RuntimeError(
                    "self_or_user_role_required requires a user_id route parameter.",
                )

            if current_user.id != user_id and current_user.role not in allowed_roles:
                current_app.logger.warning(
                    "Authorization denied: insufficient role privileges. "
                    "actor_user_id=%s actor_role=%s allowed_roles=%s "
                    "endpoint=%s",
                    current_user.id,
                    current_user.role,
                    sorted(role.value for role in allowed_roles),
                    request.endpoint or func.__name__,
                )
                abort(403)

            return func(*args, **kwargs)

        # Apply authentication outside the role check so anonymous
        # users are redirected to login before their role is inspected.
        authentication_required = (
            fresh_login_required if fresh else login_required
        )

        return authentication_required(decorated_view)

    return decorator


def sensitive_token_response_headers(view):
    """
    Apply security headers to responses containing sensitive tokens.

    Prevents browser caching and referrer leakage.
    """

    @wraps(view)
    def decorated_view(*args, **kwargs):
        @after_this_request
        def set_sensitive_response_headers(response: Response) -> Response:
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"

            return response

        return view(*args, **kwargs)

    return decorated_view
