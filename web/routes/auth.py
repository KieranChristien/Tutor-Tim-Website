from flask import Blueprint, render_template

from web.extensions import db, login_manager
from web.models.user import User

auth = Blueprint('auth', __name__)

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