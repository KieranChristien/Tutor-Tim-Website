from flask import Flask
from flask_bootstrap import Bootstrap5

from web.config import load_config
from web.extensions import csrf, db, limiter, login_manager, migrate
from web.services.currency import format_money


# --------------------------------------------------
# Application factory
# --------------------------------------------------

def create_app() -> Flask:
    app = Flask(__name__)

    # --------------------------------------------------
    # Application configuration
    # --------------------------------------------------

    app.config.from_mapping(load_config())

    # --------------------------------------------------
    # Extensions
    # --------------------------------------------------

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

    import web.models  # noqa: F401

    # --------------------------------------------------
    # Register blueprints
    # --------------------------------------------------

    from web.routes import register_blueprints

    register_blueprints(app)

    # --------------------------------------------------
    # Register template filters
    # --------------------------------------------------

    app.add_template_filter(
        format_money,
        "money",
    )

    # --------------------------------------------------
    # Register error handlers
    # --------------------------------------------------

    from web.error_handlers import register_error_handlers

    register_error_handlers(app)

    # --------------------------------------------------
    # Global security response headers
    # --------------------------------------------------

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault(
            "X-Content-Type-Options",
            "nosniff",
        )

        response.headers.setdefault(
            "X-Frame-Options",
            "DENY",
        )

        response.headers.setdefault(
            "Referrer-Policy",
            "strict-origin-when-cross-origin",
        )

        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )

        return response

    return app
