from __future__ import annotations

import sys

import pytest

from sqlalchemy import make_url, select

from scripts import reset_local_db

from web import db
from web.models.user import User

from tests.support.users import make_verified_user


# ==================================================
# FIXTURES
# ==================================================

@pytest.fixture
def reset_command(app, monkeypatch):
    """
    Run the database reset command against the pytest application.

    This prevents the command from creating a separate application
    with a different database configuration.
    """

    monkeypatch.setenv(
        "ALLOW_DESTRUCTIVE_DB_RESET",
        "true",
    )

    monkeypatch.setattr(
        reset_local_db,
        "create_app",
        lambda: app,
    )

    def run(*, confirm: bool = True) -> None:
        arguments = ["reset_local_db"]

        if confirm:
            arguments.append("--confirm-database")
            arguments.append("tutor_tim_test")

        monkeypatch.setattr(
            sys,
            "argv",
            arguments,
        )

        reset_local_db.main()

    return run


# ==================================================
# TEST HELPERS
# ==================================================

def application_table_names() -> list[str]:
    """Return the application tables targeted by the reset script."""

    return sorted(
        table.name
            for table in db.metadata.sorted_tables
            if table.schema in (None, "public")
    )


def count_application_rows() -> dict[str, int]:
    """Return the number of rows in every application table."""

    table_counts = {}

    with db.engine.connect() as connection:
        preparer = connection.dialect.identifier_preparer

        for table_name in application_table_names():
            quoted_name = preparer.quote(table_name)

            result = connection.exec_driver_sql(
                f"SELECT COUNT(*) FROM public.{quoted_name}",
            )

            table_counts[table_name] = result.scalar_one()

    return table_counts


# ==================================================
# CONFIRMATION
# ==================================================

def test_requires_confirmation(
    user_factory,
    reset_command,
):
    """
    The reset command must not execute without --confirm.
    """

    user = make_verified_user(
        user_factory,
        email="student@example.com",
    )

    user_id = user.id

    db.session.commit()

    with pytest.raises(SystemExit) as exc_info:
        reset_command(confirm=False)

    assert exc_info.value.code == 2

    # Verify that the existing data was not deleted.
    existing_user = db.session.get(User, user_id)

    assert existing_user is not None
    assert existing_user.email == "student@example.com"


# ==================================================
# DATABASE BACKEND VALIDATION
# ==================================================

def test_refuses_non_postgresql_database(
    app,
    reset_command,
    monkeypatch,
):
    """
    Database reset must only be supported for PostgreSQL.
    """

    monkeypatch.setitem(
        app.config,
        "SQLALCHEMY_DATABASE_URI",
        "sqlite:///unused_test.db",
    )

    with pytest.raises(
            RuntimeError,
            match="only supported for PostgreSQL",
    ):
        reset_command()


# ==================================================
# DATABASE HOST VALIDATION
# ==================================================

def test_refuses_remote_database(
    app,
    reset_command,
    monkeypatch,
):
    """
    Database reset must refuse databases hosted remotely.
    """

    monkeypatch.setitem(
        app.config,
        "SQLALCHEMY_DATABASE_URI",
        (
            "postgresql+psycopg://"
            "postgres:password@db.example.com/tutor_tim_test"
        ),
    )

    with pytest.raises(
            RuntimeError,
            match="Refusing to reset a non-local database",
    ):
        reset_command()


# ==================================================
# DATABASE NAME VALIDATION
# ==================================================

def test_refuses_database_without_database_name(
    app,
    reset_command,
    monkeypatch,
):
    """
    Database reset must refuse a connection URL without a database name.
    """

    monkeypatch.setitem(
        app.config,
        "SQLALCHEMY_DATABASE_URI",
        "postgresql+psycopg://localhost",
    )

    with pytest.raises(
            RuntimeError,
            match="Could not determine the target database name",
    ):
        reset_command()


# ==================================================
# APPLICATION SCHEMA VALIDATION
# ==================================================

def test_refuses_when_application_tables_are_missing(
    app,
    user_factory,
    reset_command,
    monkeypatch,
):
    """
    The reset command must refuse to proceed if the database schema
    is incomplete.

    No application data should be deleted when schema validation fails.
    """

    user = make_verified_user(
        user_factory,
        email="student@example.com",
    )

    user_id = user.id

    db.session.commit()

    required_tables = set(application_table_names())

    assert required_tables

    missing_table = sorted(required_tables)[0]

    available_tables = required_tables - {missing_table}

    class FakeInspector:
        def get_table_names(self, schema=None):
            assert schema == "public"
            return sorted(available_tables)

    monkeypatch.setattr(
        reset_local_db,
        "inspect",
        lambda _connection: FakeInspector(),
    )

    with pytest.raises(
            RuntimeError,
            match="Some application tables do not exist",
    ):
        reset_command()

    # The command should have stopped before truncating anything.
    existing_user = db.session.get(User, user_id)

    assert existing_user is not None
    assert existing_user.email == "student@example.com"


# ==================================================
# SUCCESSFUL DATABASE RESET
# ==================================================

def test_successfully_resets_application_database(
    app,
    user_factory,
    lesson_type_factory,
    reset_command,
):
    """
    A successful reset must:

    - Empty every application table.
    - Preserve tables outside application metadata.
    - Preserve migration history.
    - Preserve the database schema.
    - Reset application primary-key sequences.
    """

    database_url = make_url(
        app.config["SQLALCHEMY_DATABASE_URI"],
    )

    if database_url.get_backend_name() != "postgresql":
        pytest.skip("This test requires PostgreSQL.")

    if (database_url.host or "").lower() not in (
            reset_local_db.LOCAL_DATABASE_HOSTS
    ):
        pytest.skip(
            "Successful reset testing requires a local PostgreSQL host.",
        )

    assert database_url.database is not None
    assert database_url.database.lower().endswith("_test")

    # --------------------------------------------------
    # Create application data
    # --------------------------------------------------

    first_user = make_verified_user(
        user_factory,
        email="student@example.com",
    )

    first_user_id = first_user.id

    lesson_type = lesson_type_factory(
        name="Test lesson type",
    )

    db.session.commit()

    # Verify the user exists.
    assert db.session.get(User, first_user_id) is not None

    # IMPORTANT:
    # End the read transaction before running TRUNCATE.
    # Otherwise PostgreSQL can wait indefinitely for its
    # exclusive table locks.
    db.session.rollback()

    # --------------------------------------------------
    # Create an external migration-history test table
    # --------------------------------------------------

    with db.engine.begin() as connection:
        connection.exec_driver_sql(
            """
            DROP TABLE IF EXISTS public.reset_test_migration_history
            """,
        )

        connection.exec_driver_sql(
            """
            CREATE TABLE public.reset_test_migration_history (
                version_num VARCHAR(64) NOT NULL PRIMARY KEY
            )
            """,
        )

        connection.exec_driver_sql(
            """
            INSERT INTO public.reset_test_migration_history (version_num)
            VALUES ('test-migration-version')
            """,
        )

    try:
        # --------------------------------------------------
        # Execute reset
        # --------------------------------------------------

        reset_command()

        # --------------------------------------------------
        # Verify application tables are empty
        # --------------------------------------------------

        db.session.expire_all()

        table_counts = count_application_rows()

        assert table_counts

        for table_name, row_count in table_counts.items():
            assert row_count == 0, (
                f"Table {table_name!r} still contains "
                f"{row_count} rows after reset."
            )

        # --------------------------------------------------
        # Verify the original user was deleted
        # --------------------------------------------------

        assert db.session.get(User, first_user_id) is None

        # --------------------------------------------------
        # Verify external migration history was preserved
        # --------------------------------------------------

        with db.engine.connect() as connection:
            result = connection.exec_driver_sql(
                """
                SELECT version_num
                FROM public.reset_test_migration_history
                """,
            )

            migration_versions = result.scalars().all()

        assert migration_versions == [
            "test-migration-version",
        ]

        # --------------------------------------------------
        # Verify primary-key sequences were reset
        # --------------------------------------------------

        new_user = make_verified_user(
            user_factory,
            email="after-reset@example.com",
        )

        assert new_user.id == 1

        db.session.commit()

    finally:
        # --------------------------------------------------
        # Clean up external test table
        # --------------------------------------------------

        with db.engine.begin() as connection:
            connection.exec_driver_sql(
                """
                DROP TABLE IF EXISTS public.reset_test_migration_history
                """,
            )


# ==================================================
# EMPTY DATABASE RESET
# ==================================================

def test_can_reset_database_when_application_tables_are_empty(
    reset_command,
):
    """
    Resetting an already-empty application database should succeed.

    The operation should be safe to repeat.
    """

    # The autouse clean_database fixture gives this test an empty
    # application schema.
    reset_command()

    table_counts = count_application_rows()

    assert table_counts

    assert all(
        row_count == 0
            for row_count in table_counts.values()
    )


# ==================================================
# REPEATED RESET
# ==================================================

def test_can_reset_database_more_than_once(
    reset_command,
):
    """
    Running the reset command twice should not produce an error.
    """

    reset_command()
    reset_command()

    table_counts = count_application_rows()

    assert table_counts

    assert all(
        row_count == 0
            for row_count in table_counts.values()
    )
