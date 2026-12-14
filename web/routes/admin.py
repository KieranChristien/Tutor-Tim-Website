from flask import Blueprint, redirect, url_for, render_template, make_response
from flask_limiter.util import get_remote_address
from flask_login import current_user

from web import limiter
from web.decorators import sensitive_token_response_headers, user_role_required
from web.forms.student import AccountForm
from web.models.user import UserRole
from web.services.database import commit_session

admin = Blueprint('admin', __name__)


@admin.route(
    "/admin/account",
    methods=["GET", "POST"],
)
@user_role_required(UserRole.ADMIN)
@sensitive_token_response_headers
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def account():
    form = AccountForm()

    if not form.is_submitted():
        form.name.data = current_user.name
        form.timezone.data = current_user.timezone

    if form.validate_on_submit():

        current_user.name = form.name.data
        current_user.timezone = form.timezone.data

        if commit_session(
                success_message="Administrator account updated.",
        ):
            return redirect(
                url_for("admin.account"),
                code=303,
            )

    response = make_response(
        render_template(
            "admin/account.html",
            form=form,
        ),
    )

    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"

    return response
