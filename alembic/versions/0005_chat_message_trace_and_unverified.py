"""Chat answers: `unverified` flag for removed citations (D-P7i) and the answer's LangSmith trace
URL (P4).

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chat_message",
        sa.Column("unverified", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column("chat_message", sa.Column("langsmith_trace_url", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_message", "langsmith_trace_url")
    op.drop_column("chat_message", "unverified")
