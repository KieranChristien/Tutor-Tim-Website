from flask import Flask


def register_blueprints(app: Flask) -> None:
    """Register all application blueprints."""

    from web.routes.auth import auth
    from web.routes.main import main

    app.register_blueprint(auth)
    app.register_blueprint(main)