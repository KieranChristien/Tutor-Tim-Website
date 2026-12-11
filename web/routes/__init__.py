from flask import Flask


def register_blueprints(app: Flask) -> None:
    """Register all application blueprints."""

    from web.routes.admin import admin
    from web.routes.auth import auth
    from web.routes.main import main
    from web.routes.student import student

    app.register_blueprint(admin)
    app.register_blueprint(auth)
    app.register_blueprint(main)
    app.register_blueprint(student)
