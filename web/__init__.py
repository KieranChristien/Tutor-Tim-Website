from flask import Flask
from flask_bootstrap import Bootstrap5

from web.config import load_config
from web.config.extensions import csrf, db, limiter, login_manager, migrate
from web.config.logging import configure_logging
from web.config.request_hooks import register_request_hooks
from web.services.currency import format_money


# --------------------------------------------------
# Application factory
# --------------------------------------------------

def create_app() -> Flask:
    app = Flask(__name__)

    # Configuration
    app.config.from_mapping(load_config())

    # Logging
    configure_logging(app)

    # HTTP request and response hooks
    register_request_hooks(app)

    # Extensions
    Bootstrap5(app)

    db.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    # Flask-Login configuration
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access this page."
    login_manager.login_message_category = "notice"
    login_manager.refresh_view = "auth.reauthenticate"
    login_manager.needs_refresh_message = "Please reauthenticate to access this page."
    login_manager.needs_refresh_message_category = "warning"
    login_manager.session_protection = "strong"

    # Import models before registering database-dependent components.
    import web.models  # noqa: F401

    # Blueprints
    from web.routes import register_blueprints

    register_blueprints(app)

    # Template filters
    app.add_template_filter(format_money, "money")

    # Error handlers
    from web.config.error_handlers import register_error_handlers

    register_error_handlers(app)

    return app
