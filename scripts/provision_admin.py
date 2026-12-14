from __future__ import annotations

import argparse
import sys

from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from web import create_app, db
from web.models.audit_log import AuditActorType, AuditLog
from web.models.user import User, UserRole

# A fixed PostgreSQL advisory-lock key ensures that two provisioning
# processes cannot simultaneously create the first administrator.
FIRST_ADMIN_LOCK_KEY = 741852963

FIRST_ADMIN_AUDIT_ACTION = "admin.first_admin.provisioned"


class ProvisioningError(RuntimeError):
    """Raised when first-admin provisioning cannot safely proceed."""


def normalise_email(email: str) -> str:
    """Normalise an email address in the same way as the application."""

    return email.strip().lower()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Promote an existing verified student account "
            "to the first administrator account."
        ),
    )

    parser.add_argument(
        "email",
        help="Email address of the existing account to promote.",
    )

    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Confirm that the account should be promoted to administrator.",
    )

    return parser


def provision_first_admin(email: str) -> User:
    """
    Promote an eligible student account to administrator.

    This operation:
    - Requires that no administrator already exists.
    - Requires an existing, active, verified student account.
    - Rejects deleted and anonymised accounts.
    - Increments session_version to invalidate existing sessions.
    - Creates a system audit-log entry.
    - Preserves all existing application data.
    """

    email = normalise_email(email)

    if not email:
        raise ProvisioningError("An email address is required.")

    # The caller must already be inside an application context.
    with db.session.begin():

        # Prevent concurrent provisioning attempts.
        db.session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": FIRST_ADMIN_LOCK_KEY},
        )

        # Refuse to proceed if an administrator already exists.
        existing_admin_id = db.session.scalar(
            select(User.id)
            .where(User.role == UserRole.ADMIN)
            .limit(1),
        )

        if existing_admin_id is not None:
            raise ProvisioningError(
                "An administrator account already exists. "
                "First-admin provisioning is no longer permitted.",
            )

        # Lock the target account while validating and promoting it.
        user = db.session.scalar(
            select(User)
            .where(User.email == email)
            .with_for_update(),
        )

        if user is None:
            raise ProvisioningError(
                f"No account exists with the email address {email!r}.",
            )

        if not user.is_active:
            raise ProvisioningError(
                "The target account is inactive.",
            )

        if user.deleted_at is not None:
            raise ProvisioningError(
                "The target account has been deleted.",
            )

        if user.anonymized_at is not None:
            raise ProvisioningError(
                "The target account has been anonymised.",
            )

        if user.email_verified_at is None:
            raise ProvisioningError(
                "The target account must have a verified email address.",
            )

        if user.role != UserRole.STUDENT:
            raise ProvisioningError(
                "Only an existing student account can be promoted.",
            )

        # Record the original values for the audit log.
        old_values = {
            "role": user.role.value,
            "session_version": user.session_version,
        }

        # Promote the account and invalidate existing sessions.
        user.role = UserRole.ADMIN
        user.session_version += 1

        new_values = {
            "role": user.role.value,
            "session_version": user.session_version,
        }

        # Record the operation as a system action. There is no
        # authenticated administrator yet, so actor_user_id is NULL.
        audit_log = AuditLog(
            actor_type=AuditActorType.SYSTEM,
            action=FIRST_ADMIN_AUDIT_ACTION,
            entity_type="user",
            entity_id=str(user.id),
            old_values=old_values,
            new_values=new_values,
            metadata_={
                "provisioning_method": "cli",
                "target_email": email,
            },
        )

        db.session.add(audit_log)
        db.session.flush()

        return user


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.confirm:
        parser.error(
            "Provisioning not confirmed. "
            "Pass --confirm to promote the account.",
        )

    email = normalise_email(args.email)

    if not email:
        parser.error("An email address is required.")

    app = create_app()

    try:
        with app.app_context():

            # Advisory transaction locks are PostgreSQL-specific.
            database_uri = app.config.get("SQLALCHEMY_DATABASE_URI")

            if not database_uri:
                raise ProvisioningError(
                    "The application database URI is not configured.",
                )

            database_url = make_url(database_uri)

            if database_url.get_backend_name() != "postgresql":
                raise ProvisioningError(
                    "First-admin provisioning requires PostgreSQL.",
                )

            user = provision_first_admin(email)

            print()
            print("FIRST ADMINISTRATOR PROVISIONED")
            print("--------------------------------")
            print(f"User ID: {user.id}")
            print(f"Name:    {user.name}")
            print(f"Email:   {user.email}")
            print(f"Role:    {user.role.value}")
            print()
            print("The account has been promoted successfully.")
            print("Existing application data has not been modified.")
            print("An audit-log entry has been created.")
            print()

            return 0

    except ProvisioningError as error:
        print(
            f"ERROR: {error}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
