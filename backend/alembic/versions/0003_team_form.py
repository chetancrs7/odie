"""Add team_form, the recent results of each team.

The training script fills it, so the quant model can look up form without the match history.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX = "ix_team_form_league_code_team_name"


def upgrade() -> None:
    op.create_table(
        "team_form",
        sa.Column("team_name", sa.String(128), primary_key=True),
        sa.Column("league_code", sa.Integer, nullable=False),
        sa.Column("last_5_points_avg", sa.Numeric(4, 3), nullable=False),
        sa.Column("goals_for_5_avg", sa.Numeric(4, 3), nullable=False),
        sa.Column("goals_against_5_avg", sa.Numeric(4, 3), nullable=False),
        sa.Column("rest_days", sa.Integer, nullable=False, server_default="7"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(INDEX, "team_form", ["league_code", "team_name"])


def downgrade() -> None:
    op.drop_index(INDEX, table_name="team_form")
    op.drop_table("team_form")
