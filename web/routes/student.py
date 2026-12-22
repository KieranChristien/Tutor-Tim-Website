from flask import (
    Blueprint,
    redirect,
    render_template,
    url_for, current_app,
)
from flask_limiter.util import get_remote_address
from flask_login import current_user

from web import limiter
from web.config.decorators import user_role_required, sensitive_token_response_headers
from web.forms.student import AccountForm
from web.models.user import UserRole
from web.services.audit import record_user_audit_event
from web.services.database import commit_session

student = Blueprint('student', __name__, url_prefix="/student")


@student.route("/account", methods=["GET", "POST"])
@sensitive_token_response_headers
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
        old_values = {
            "name": current_user.name,
            "timezone": current_user.timezone,
        }

        new_values = {
            "name": form.name.data,
            "timezone": form.timezone.data,
        }

        changed_fields = [
            field
            for field, old_value in old_values.items()
            if old_value != new_values[field]
        ]

        if not changed_fields:
            return redirect(
                url_for("student.account"),
                code=303,
            )

        current_user.name = form.name.data
        current_user.timezone = form.timezone.data

        record_user_audit_event(
            actor=current_user,
            action="student.profile_updated",
            entity_type="user",
            entity_id=current_user.id,
            old_values=old_values,
            new_values=new_values,
        )

        if commit_session(
                success_message="Your account has been updated.",
                debug_message=(
                        "Failed to commit successful student account update and "
                        "audit event."
                ),
        ):
            current_app.logger.info(
                "Student account update successful. user_id=%s, changed_fields=%s",
                current_user.id,
                ",".join(changed_fields),
            )

            return redirect(
                url_for("student.account"),
                code=303,
            )

    return render_template(
        "student/account.html",
        form=form,
    )
