from flask import Blueprint, render_template, redirect, url_for
from flask_limiter.util import get_remote_address
from flask_login import current_user, login_required

from web import limiter
from web.forms.student import ProfileForm
from web.services.database import commit_session

student = Blueprint('student', __name__, url_prefix="/account")


@student.route("/profile", methods=["GET", "POST"])
@login_required
@limiter.limit(
    "10 per minute",
    key_func=get_remote_address,
    methods=["POST"],
)
def profile():
    form = ProfileForm()

    # Populate the form when initially viewing the page.
    if not form.is_submitted():
        form.name.data = current_user.name
        form.timezone.data = current_user.timezone

    # Process profile updates.
    if form.validate_on_submit():
        current_user.name = form.name.data
        current_user.timezone = form.timezone.data

        if commit_session(
                success_message="Your profile has been updated.",
        ):
            return redirect(url_for("student.profile"))

    return render_template(
        "student/profile.html",
        form=form,
    )
