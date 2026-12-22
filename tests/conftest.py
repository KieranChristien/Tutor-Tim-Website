from __future__ import annotations

import os
import sys
from ipaddress import ip_address
from itertools import count
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pytest

from flask import abort, g, request, session
from flask_login import login_user
from sqlalchemy.engine import make_url

from web import create_app
from web.config.decorators import (
    self_or_user_role_required,
    user_role_required,
)
from web.config.extensions import db, limiter, login_manager
from web.models.user import User, UserRole
from web.security.passwords import password_hash_fingerprint

_TEST_CLIENT_IPS = count(1)


# ==================================================
# APPLICATION FIXTURES
# ==================================================

@pytest.fixture(scope="session")
def app():
    """
    Create the application against an explicitly named,
    disposable PostgreSQL test database.
    """

    database_uri = os.environ.get("TEST_DATABASE_URI", "").strip()

    if not database_uri:
        pytest.fail(
            "Set TEST_DATABASE_URI to a dedicated PostgreSQL database, "
            "for example tutor_tim_test. Tests will not use DATABASE_URI.",
        )

    url = make_url(database_uri)

    if not url.database or not url.database.lower().endswith("_test"):
        pytest.fail(
            "Refusing to run destructive test setup: the database name "
            "in TEST_DATABASE_URI must end with '_test'.",
        )

    if url.get_backend_name() != "postgresql":
        pytest.fail(
            "The full test suite requires PostgreSQL; SQLite does not "
            "support the application's exclusion constraints or "
            "row-locking semantics.",
        )

    # --------------------------------------------------
    # Preserve environment
    # --------------------------------------------------

    previous = {
        name: os.environ.get(name)
        for name in (
            "DATABASE_URI",
            "FLASK_KEY",
            "FLASK_DEBUG",
            "RATELIMIT_STORAGE_URI",
            "RATELIMIT_HMAC_KEY",
            "AUTH_NOTIFICATION_FERNET_KEY",
            "PUBLIC_BASE_URL",
        )
    }

    flask_app = None
    database_initialized = False

    try:
        # --------------------------------------------------
        # Configure test environment
        # --------------------------------------------------

        os.environ["DATABASE_URI"] = database_uri
        os.environ["FLASK_KEY"] = "pytest-only-secret-key"
        os.environ["FLASK_DEBUG"] = "false"
        os.environ["RATELIMIT_STORAGE_URI"] = "memory://"
        os.environ["RATELIMIT_HMAC_KEY"] = "pytest-only-hmac-key"
        os.environ["AUTH_NOTIFICATION_FERNET_KEY"] = (
            "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        )
        os.environ["PUBLIC_BASE_URL"] = "https://example.test"

        # --------------------------------------------------
        # Create application
        # --------------------------------------------------

        flask_app = create_app()

        flask_app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
        )

        @flask_app.teardown_request
        def clear_cached_login_user(_exception=None):
            """
            Prevent Flask-Login's cached user from leaking
            between requests sharing the same test app context.
            """
            g.pop("_login_user", None)

        # --------------------------------------------------
        # Initialise database
        # --------------------------------------------------

        with flask_app.app_context():
            with db.engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE EXTENSION IF NOT EXISTS btree_gist",
                )

            db.create_all()
            database_initialized = True

        yield flask_app

    finally:
        # --------------------------------------------------
        # Dispose of database
        # --------------------------------------------------

        try:
            if flask_app is not None:
                with flask_app.app_context():
                    db.session.remove()

                    try:
                        if database_initialized:
                            db.drop_all()
                    finally:
                        db.engine.dispose()

        finally:
            # --------------------------------------------------
            # Restore environment
            # --------------------------------------------------

            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


@pytest.fixture(autouse=True)
def clean_database(app):
    """
    Give each test an empty database schema and
    a clean SQLAlchemy session.
    """

    with app.app_context():
        db.session.remove()

        db.drop_all()
        db.create_all()

        try:
            yield
        finally:
            db.session.rollback()
            db.session.remove()


@pytest.fixture
def db_session():
    """Provide the current SQLAlchemy session."""

    return db.session


@pytest.fixture
def client(app):
    """Provide a Flask test client."""

    return app.test_client()


# ==================================================
# ERROR HANDLING AND AUTHENTICATION TEST ROUTES
# ==================================================

@pytest.fixture(scope="session", autouse=True)
def register_error_test_routes(app):
    """
    Register routes used exclusively for testing error
    handling and authentication.

    These routes are registered only on the pytest application,
    not on the production application.
    """

    # Preserve the original Flask-Login configuration.
    original_login_view = login_manager.login_view
    original_refresh_view = login_manager.refresh_view

    try:

        # --------------------------------------------------
        # 400 - Bad Request
        # --------------------------------------------------

        @app.post("/_test/errors/invalid-json")
        def test_invalid_json():
            request.get_json(force=True)
            return "", 204

        # --------------------------------------------------
        # Login and reauthentication destinations
        # --------------------------------------------------

        @app.get("/_test/login-required")
        def test_login_required():
            return "Login required.", 200

        @app.get("/_test/reauthenticate")
        def test_reauthenticate():
            return "Fresh login required.", 200

        login_manager.login_view = "test_login_required"
        login_manager.refresh_view = "test_reauthenticate"

        # --------------------------------------------------
        # Test authentication helper
        # --------------------------------------------------

        @app.post("/_test/login/<int:user_id>")
        def test_login_user(user_id: int):
            user = db.session.get(User, user_id)

            if user is None:
                abort(404)

            fresh = (
                request.args.get("fresh", "true").lower()
                in {"true", "1", "yes"}
            )

            if not login_user(user, fresh=fresh):
                abort(403)

            session["_password_hash_fingerprint"] = (
                password_hash_fingerprint(user.password_hash)
            )

            session["_session_version"] = user.session_version

            return "", 204

        # --------------------------------------------------
        # Standard authentication tests
        # --------------------------------------------------

        @app.get("/_test/errors/admin")
        @user_role_required(UserRole.ADMIN)
        def test_admin_access():
            return "Administrator access granted.", 200

        @app.get("/_test/errors/users/<int:user_id>")
        @self_or_user_role_required(UserRole.ADMIN)
        def test_self_or_admin_access(user_id: int):
            return "Account access granted.", 200

        # --------------------------------------------------
        # Fresh authentication tests
        # --------------------------------------------------

        @app.get("/_test/errors/fresh-admin")
        @user_role_required(UserRole.ADMIN, fresh=True)
        def test_fresh_admin_access():
            return "Fresh administrator access granted.", 200

        @app.get("/_test/errors/fresh-users/<int:user_id>")
        @self_or_user_role_required(UserRole.ADMIN, fresh=True)
        def test_fresh_self_or_admin_access(user_id: int):
            return "Fresh account access granted.", 200

        # --------------------------------------------------
        # 405 - Method Not Allowed
        # --------------------------------------------------

        # POST / will produce a genuine 405 response
        # because the homepage only accepts GET.

        # --------------------------------------------------
        # 413 - Request Entity Too Large
        # --------------------------------------------------

        @app.post("/_test/errors/upload")
        def test_upload():
            request.get_data()
            return "", 204

        # --------------------------------------------------
        # 429 - Too Many Requests
        # --------------------------------------------------

        @app.get("/_test/errors/rate-limit")
        @limiter.limit("1 per minute")
        def test_rate_limit():
            return "Request successful.", 200

        # --------------------------------------------------
        # 500 - Internal Server Error
        # --------------------------------------------------

        @app.get("/_test/errors/internal")
        def test_internal_error():
            raise RuntimeError("Intentional test exception.")

        yield app

    finally:
        # Restore the original Flask-Login configuration.
        login_manager.login_view = original_login_view
        login_manager.refresh_view = original_refresh_view


@pytest.fixture(autouse=True)
def isolate_client_ip(client):
    """
    Give each test a unique IP address.

    Requests made by the same test client retain the same address,
    so rate-limit behaviour can still be tested within a test.
    """

    ip_number = next(_TEST_CLIENT_IPS)

    client.environ_base["REMOTE_ADDR"] = str(
        ip_address(0x0A000000 + ip_number),
    )


# ==================================================
# SHARED TEST FACTORIES
# ==================================================

pytest_plugins = (
    "tests.factories",
)
