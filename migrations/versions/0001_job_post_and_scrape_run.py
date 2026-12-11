"""Create job_post and scrape_run.

Revision ID: 0001
Revises:
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "scrape_run",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("keyword", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("search_pages_fetched", sa.Integer(), nullable=False),
        sa.Column("job_posts_fetched", sa.Integer(), nullable=False),
        sa.Column("new_job_posts_saved", sa.Integer(), nullable=False),
        sa.Column("stop_reason", sa.String(16), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("database_size_bytes", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "stop_reason IN ('caught_up', 'blocked', 'page_cap', 'error')",
            name="scrape_run_stop_reason_check",
        ),
    )
    op.create_table(
        "job_post",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("onlinejobs_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.Date(), nullable=True),
        sa.Column("type_of_work", sa.Text(), nullable=True),
        sa.Column("wage_text", sa.Text(), nullable=True),
        sa.Column("hours_per_week_text", sa.Text(), nullable=True),
        sa.Column("description_markdown", sa.Text(), nullable=False),
        sa.Column("scraped_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "first_scrape_run_id",
            sa.Integer(),
            sa.ForeignKey("scrape_run.id"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("job_post")
    op.drop_table("scrape_run")
