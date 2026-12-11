from flask import (
    Blueprint,
    make_response,
    redirect,
    render_template,
    url_for,
)
from flask_limiter.util import get_remote_address
from flask_login import current_user

from web import limiter
from web.decorators import user_role_required
from web.forms.student import AccountForm
from web.models.user import UserRole
from web.services.database import commit_session

student = Blueprint('student', __name__, url_prefix="/student")


@student.route("/account", methods=["GET", "POST"])
@user_role_required(UserRole.STUDENT)
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def account():
    form = AccountForm()

    # Populate the form when initially viewing the page.
    if not form.is_submitted():
        form.name.data = current_user.name
        form.timezone.data = current_user.timezone

    # Process profile updates.
    if form.validate_on_submit():
        current_user.name = form.name.data
        current_user.timezone = form.timezone.data

        if commit_session(
                success_message="Your account has been updated.",
        ):
            return redirect(url_for("student.account"))

    response = make_response(
        render_template(
            "student/account.html",
            form=form,
        ),
    )

    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"

    return response
