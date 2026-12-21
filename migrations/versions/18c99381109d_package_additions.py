"""Package additions

Revision ID: 18c99381109d
Revises: d703bc8eb7cd
Create Date: 2026-12-21 01:25:41.038043

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '18c99381109d'
down_revision = 'd703bc8eb7cd'
branch_labels = None
depends_on = None


def upgrade():
    # --------------------------------------------------
    # Add new catalogue package fields
    # --------------------------------------------------

    with op.batch_alter_table("packages", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "display_label",
                sa.String(length=80),
                nullable=True,
            ),
        )

        batch_op.add_column(
            sa.Column(
                "ideal_for",
                sa.String(length=200),
                nullable=True,
            ),
        )

        batch_op.add_column(
            sa.Column(
                "recommended_pace",
                sa.String(length=100),
                nullable=True,
            ),
        )

        batch_op.add_column(
            sa.Column(
                "is_one_time",
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
            ),
        )

        batch_op.create_check_constraint(
            "ck_packages_display_label",
            """
            (
                length(trim(display_label)) > 0
                AND display_label = upper(display_label)
            )
            OR display_label IS NULL
            """,
        )

        batch_op.create_check_constraint(
            "ck_packages_ideal_for",
            """
            length(trim(ideal_for)) > 0
            OR ideal_for IS NULL
            """,
        )

        batch_op.create_check_constraint(
            "ck_packages_recommended_pace",
            """
            length(trim(recommended_pace)) > 0
            OR recommended_pace IS NULL
            """,
        )

    # --------------------------------------------------
    # Add student-package snapshot fields
    # --------------------------------------------------

    with op.batch_alter_table("student_packages", schema=None) as batch_op:
        # Add nullable temporarily so existing records can be populated.
        batch_op.add_column(
            sa.Column(
                "package_name",
                sa.String(length=100),
                nullable=True,
            ),
        )

        batch_op.add_column(
            sa.Column(
                "is_one_time",
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
            ),
        )

        # Rename the existing timestamp instead of replacing it.
        batch_op.alter_column(
            "purchased_at",
            new_column_name="acquired_at",
            existing_type=sa.DateTime(timezone=True),
            existing_nullable=False,
            existing_server_default=sa.text("now()"),
        )

    # --------------------------------------------------
    # Backfill historical acquisition snapshots
    # --------------------------------------------------

    connection = op.get_bind()

    connection.execute(
        sa.text(
            """
            UPDATE student_packages AS student_package
            SET
                package_name = package.name,
                is_one_time = package.is_one_time
            FROM packages AS package
            WHERE package.id = student_package.package_id
            """
        ),
    )

    # Ensure no historical rows remain unpopulated.
    missing_package_names = connection.scalar(
        sa.text(
            """
            SELECT COUNT(*)
            FROM student_packages
            WHERE package_name IS NULL
            """
        ),
    )

    if missing_package_names:
        raise RuntimeError(
            "Unable to backfill package names for all student packages.",
        )

    # --------------------------------------------------
    # Finalise student-package constraints and indexes
    # --------------------------------------------------

    with op.batch_alter_table("student_packages", schema=None) as batch_op:
        batch_op.alter_column(
            "package_name",
            existing_type=sa.String(length=100),
            nullable=False,
        )

        batch_op.create_check_constraint(
            "ck_student_packages_package_name_not_empty",
            "length(trim(package_name)) > 0",
        )

        batch_op.create_index(
            "uq_student_packages_one_time_claim",
            ["student_id", "package_id"],
            unique=True,
            postgresql_where=sa.text(
                """
                is_one_time IS TRUE
                AND status <> 'refunded'
                """
            ),
            sqlite_where=sa.text(
                """
                is_one_time IS TRUE
                AND status <> 'refunded'
                """
            ),
        )


def downgrade():
    # --------------------------------------------------
    # Revert student-package changes
    # --------------------------------------------------

    with op.batch_alter_table("student_packages", schema=None) as batch_op:
        batch_op.drop_constraint(
            "ck_student_packages_package_name_not_empty",
            type_="check",
        )

        batch_op.drop_index(
            "uq_student_packages_one_time_claim",
        )

        # Preserve the original timestamp values when reverting the rename.
        batch_op.alter_column(
            "acquired_at",
            new_column_name="purchased_at",
            existing_type=sa.DateTime(timezone=True),
            existing_nullable=False,
            existing_server_default=sa.text("now()"),
        )

        batch_op.drop_column("is_one_time")
        batch_op.drop_column("package_name")

    # --------------------------------------------------
    # Revert catalogue package changes
    # --------------------------------------------------

    with op.batch_alter_table("packages", schema=None) as batch_op:
        batch_op.drop_constraint(
            "ck_packages_recommended_pace",
            type_="check",
        )

        batch_op.drop_constraint(
            "ck_packages_ideal_for",
            type_="check",
        )

        batch_op.drop_constraint(
            "ck_packages_display_label",
            type_="check",
        )

        batch_op.drop_column("is_one_time")
        batch_op.drop_column("recommended_pace")
        batch_op.drop_column("ideal_for")
        batch_op.drop_column("display_label")
