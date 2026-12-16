"""Create label: one hand-written Label per Job Post.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _allowed_values_check(column: str, values: Sequence[str]) -> sa.CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=f"label_{column}_check")


def _non_negative_check(column: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(f"{column} >= 0", name=f"label_{column}_check")


def _text_array(name: str) -> sa.Column[list[str]]:
    return sa.Column(
        name,
        postgresql.ARRAY(sa.Text()),
        nullable=False,
        server_default=sa.text("'{}'"),
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "label",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "job_post_id",
            sa.Integer(),
            sa.ForeignKey("job_post.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("employment_type", sa.Text(), nullable=True),
        sa.Column("role_category", sa.Text(), nullable=True),
        sa.Column("seniority", sa.Text(), nullable=True),
        sa.Column("years_experience_min", sa.Integer(), nullable=True),
        sa.Column("salary_min", sa.Numeric(), nullable=True),
        sa.Column("salary_max", sa.Numeric(), nullable=True),
        sa.Column("salary_currency", sa.Text(), nullable=True),
        sa.Column("salary_period", sa.Text(), nullable=True),
        sa.Column("hours_per_week_min", sa.Integer(), nullable=True),
        sa.Column("hours_per_week_max", sa.Integer(), nullable=True),
        sa.Column("shift", sa.Text(), nullable=True),
        sa.Column("client_timezone", sa.Text(), nullable=True),
        sa.Column("company_name", sa.Text(), nullable=True),
        _text_array("tools_required"),
        _text_array("tools_nice_to_have"),
        _text_array("application_steps"),
        sa.Column("would_apply", sa.Boolean(), nullable=True),
        sa.Column("apply_reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "labeled_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        _allowed_values_check("employment_type", ["full_time", "part_time", "gig"]),
        _allowed_values_check(
            "role_category",
            [
                "software_dev",
                "design",
                "video",
                "writing",
                "marketing",
                "virtual_assistant",
                "customer_support",
                "sales",
                "bookkeeping",
                "data_entry",
                "project_management",
                "other",
            ],
        ),
        _allowed_values_check("seniority", ["junior", "mid", "senior", "lead"]),
        _allowed_values_check("salary_period", ["hour", "day", "week", "month", "project"]),
        _allowed_values_check("shift", ["day", "night", "flexible"]),
        sa.CheckConstraint(
            "salary_currency ~ '^[A-Z]{3}$'",
            name="label_salary_currency_check",
        ),
        *(
            _non_negative_check(column)
            for column in [
                "years_experience_min",
                "salary_min",
                "salary_max",
                "hours_per_week_min",
                "hours_per_week_max",
            ]
        ),
        sa.CheckConstraint(
            "salary_min <= salary_max",
            name="label_salary_range_check",
        ),
        sa.CheckConstraint(
            "hours_per_week_min <= hours_per_week_max",
            name="label_hours_per_week_range_check",
        ),
    )
    # The table editor bypasses the ORM, so the database keeps updated_at itself.
    op.execute(
        """
        CREATE FUNCTION label_set_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := now();
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER label_set_updated_at
        BEFORE UPDATE ON label
        FOR EACH ROW EXECUTE FUNCTION label_set_updated_at()
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("label")
    op.execute("DROP FUNCTION label_set_updated_at()")
