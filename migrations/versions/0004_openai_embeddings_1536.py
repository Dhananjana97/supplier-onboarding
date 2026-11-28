"""Embeddings switch to OpenAI text-embedding-3-small at 1536 dimensions (T91).

Vectors of a different model and size can't be converted, so the knowledge base is emptied
(kb_chunk + kb_source) and re-embedded by the next `python -m onboarding.kb load` / kb-load run.
The supplier table is not touched.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _resize(dimensions: int) -> None:
    op.execute("DELETE FROM kb_chunk")
    op.execute("DELETE FROM kb_source")
    op.execute(f"ALTER TABLE kb_chunk ALTER COLUMN embedding TYPE vector({dimensions})")


def upgrade() -> None:
    _resize(1536)


def downgrade() -> None:
    _resize(1024)
