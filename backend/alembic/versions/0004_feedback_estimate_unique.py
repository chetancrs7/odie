"""Allow one feedback and one estimate per analysis and user.

No columns change. The indexes are partial: rows without a user are not limited, and rows with a
user can be written with INSERT ... ON CONFLICT (analysis_id, user_id) WHERE user_id IS NOT NULL.

The upgrade fails if a user already has several rows for one analysis. To keep only the newest
one, run this first, and the same for user_estimates:

    DELETE FROM feedback older USING feedback newer
    WHERE older.analysis_id = newer.analysis_id
      AND older.user_id = newer.user_id
      AND older.id < newer.id;

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_feedback_analysis_user "
        "ON feedback (analysis_id, user_id) WHERE user_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_estimates_analysis_user "
        "ON user_estimates (analysis_id, user_id) WHERE user_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_user_estimates_analysis_user")
    op.execute("DROP INDEX IF EXISTS uq_feedback_analysis_user")
