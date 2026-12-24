"""Allow one tick per match, market, bookmaker and timestamp.

Ingestion and the DynamoDB sync can process the same tick more than once. This constraint
lets them insert with ON CONFLICT DO NOTHING, so repeated runs add no duplicates.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "uq_odds_ticks_match_market_bookmaker_ts"


def upgrade() -> None:
    op.create_unique_constraint(
        CONSTRAINT, "odds_ticks", ["match_id", "market", "bookmaker", "timestamp"]
    )


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, "odds_ticks", type_="unique")
