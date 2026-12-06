from flask import Flask
from flask_bootstrap import Bootstrap5

from web.config import load_config
from web.extensions import db, migrate, limiter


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

    import web.models  # noqa: F401

    # --------------------------------------------------
    # Register blueprints
    # --------------------------------------------------

    from web.routes import register_blueprints

    register_blueprints(app)

    return app
