from __future__ import annotations

import argparse
import os

from sqlalchemy import inspect
from sqlalchemy.engine import make_url

from web import create_app
from web.config.extensions import db

LOCAL_DATABASE_HOSTS = {
    "localhost",
    "127.0.0.1",
    "::1",
}

PROTECTED_DATABASES = {
    "postgres",
    "template0",
    "template1",
}

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clear all application data from the local PostgreSQL database.",
    )

    parser.add_argument(
        "--confirm-database",
        required=True,
        metavar="DATABASE_NAME",
        help=(
            "The exact database name to confirm. "
            "This must match the configured database."
        ),
    )

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    app = create_app()

    database_url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])

    # --------------------------------------------------
    # Explicit destructive-operation opt-in
    # --------------------------------------------------

    reset_allowed = os.environ.get(
        "ALLOW_DESTRUCTIVE_DB_RESET",
        "",
    ).strip().lower()

    if reset_allowed not in {"1", "true", "yes"}:
        raise RuntimeError(
            "Destructive database reset is disabled. "
            "Set ALLOW_DESTRUCTIVE_DB_RESET=true in your "
            "local environment to enable it.",
        )

    # --------------------------------------------------
    # Safety checks
    # --------------------------------------------------

    if database_url.get_backend_name() != "postgresql":
        raise RuntimeError("Database reset is only supported for PostgreSQL.")

    database_host = (database_url.host or "").lower()

    if database_host not in LOCAL_DATABASE_HOSTS:
        raise RuntimeError(
            f"Refusing to reset a non-local database. Detected host: "
            f"{database_host or 'unknown'}",
        )

    database_name = database_url.database

    if not database_name:
        raise RuntimeError(
            "Could not determine the target database name.",
        )

    if database_name.lower() in PROTECTED_DATABASES:
        raise RuntimeError(
            f"Refusing to reset protected database {database_name!r}.",
        )

    if args.confirm_database != database_name:
        raise RuntimeError(
            "Database confirmation does not match the configured database. "
            f"Expected {database_name!r}.",
        )

    print()
    print("LOCAL DATABASE RESET")
    print("--------------------")
    print(f"Database: {database_url.database}")
    print(f"Host:     {database_host}")
    print()
    print("All application data will be permanently deleted.")
    print("Database tables and migration history will be preserved.")
    print()

    # --------------------------------------------------
    # Find application tables
    # --------------------------------------------------

    with app.app_context():

        application_tables = sorted(
            table.name
                for table in db.metadata.sorted_tables
                if table.schema in (None, "public")
        )

        if not application_tables:
            raise RuntimeError(
                "No application tables were found in SQLAlchemy metadata.",
            )

        # --------------------------------------------------
        # Validate database schema
        # --------------------------------------------------

        with db.engine.begin() as connection:

            existing_tables = set(
                inspect(connection).get_table_names(
                    schema="public",
                ),
            )

            missing_tables = (
                set(application_tables) - existing_tables
            )

            if missing_tables:
                raise RuntimeError(
                    "Some application tables do not exist. "
                    "Run your database migrations first. Missing: "
                    + ", ".join(sorted(missing_tables)),
                )

            # --------------------------------------------------
            # Truncate every application table
            # --------------------------------------------------

            identifier_preparer = (
                connection.dialect.identifier_preparer
            )

            qualified_tables = ", ".join(
                f"public.{identifier_preparer.quote(table_name)}"
                    for table_name in application_tables
            )

            connection.exec_driver_sql(
                f"""
                TRUNCATE TABLE {qualified_tables}
                RESTART IDENTITY
                """,
            )

        # --------------------------------------------------
        # Done
        # --------------------------------------------------

        print("Database successfully reset!")
        print()
        print(f"Tables emptied: {len(application_tables)}")

        for table_name in application_tables:
            print(f"  - {table_name}")

        print()
        print("Primary key sequences have been reset.")
        print("Alembic migration history has been preserved.")


if __name__ == "__main__":
    main()
