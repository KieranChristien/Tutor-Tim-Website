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

ALEMBIC_VERSION_TABLE = "alembic_version"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Drop all application tables and Alembic migration state "
            "from a local PostgreSQL database."
        ),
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


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    app = create_app()

    database_url = make_url(
        app.config["SQLALCHEMY_DATABASE_URI"],
    )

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
    # Database safety checks
    # --------------------------------------------------

    if database_url.get_backend_name() != "postgresql":
        raise RuntimeError(
            "Schema reset is only supported for PostgreSQL.",
        )

    database_host = (database_url.host or "").lower()

    if database_host not in LOCAL_DATABASE_HOSTS:
        raise RuntimeError(
            "Refusing to reset a non-local database. "
            f"Detected host: {database_host or 'unknown'}.",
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

    # --------------------------------------------------
    # Load application table metadata
    # --------------------------------------------------

    with app.app_context():

        application_tables = [
            table
            for table in db.metadata.sorted_tables
            if table.schema in (None, "public")
        ]

        if not application_tables:
            raise RuntimeError(
                "No application tables were found in SQLAlchemy metadata.",
            )

        application_table_names = sorted(
            table.name
                for table in application_tables
        )

        print()
        print("LOCAL APPLICATION SCHEMA RESET")
        print("--------------------------------")
        print(f"Database: {database_name}")
        print(f"Host:     {database_host}")
        print()
        print("The following will be permanently deleted:")
        print("  - All SQLAlchemy application tables")
        print("  - The Alembic alembic_version table")
        print("  - Application records, indexes and constraints")
        print()
        print("The PostgreSQL database itself will be preserved.")
        print("Objects outside the application metadata will not be dropped.")
        print()

        # --------------------------------------------------
        # Drop the application schema
        # --------------------------------------------------

        with db.engine.begin() as connection:

            # Ensure tables without an explicit schema are resolved
            # against public while they are being dropped.
            connection.exec_driver_sql(
                "SET LOCAL search_path TO public",
            )

            existing_tables = set(
                inspect(connection).get_table_names(
                    schema="public",
                ),
            )

            managed_table_names = {
                table.name
                for table in application_tables
            }

            allowed_table_names = (
                managed_table_names
                | {ALEMBIC_VERSION_TABLE}
            )

            unmanaged_tables = (
                existing_tables - allowed_table_names
            )

            if unmanaged_tables:
                raise RuntimeError(
                    "Unexpected tables were found in the public schema. "
                    "Review them before resetting the application schema: "
                    + ", ".join(sorted(unmanaged_tables)),
                )

            # Drop every table registered in SQLAlchemy metadata.
            # SQLAlchemy orders the drops around foreign-key dependencies.
            db.metadata.drop_all(
                bind=connection,
                tables=application_tables,
                checkfirst=True,
            )

            # Alembic's version table is not part of application metadata.
            if ALEMBIC_VERSION_TABLE in existing_tables:
                connection.exec_driver_sql(
                    'DROP TABLE IF EXISTS public."alembic_version"',
                )

        # --------------------------------------------------
        # Completion
        # --------------------------------------------------

        print("Application schema successfully removed.")
        print()
        print(f"Application tables processed: {len(application_table_names)}")

        for table_name in application_table_names:
            print(f"  - {table_name}")

        if ALEMBIC_VERSION_TABLE in existing_tables:
            print(f"  - {ALEMBIC_VERSION_TABLE}")

        print()
        print("The database is now ready for a new initial migration.")
        print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
