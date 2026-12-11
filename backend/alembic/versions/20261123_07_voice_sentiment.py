"""Add voice_analyses table for earnings call acoustic and vocal sentiment.

Revision ID: 20261123_07
Revises: 20261121_06
Create Date: 2026-11-23
"""

from alembic import op
import sqlalchemy as sa

revision = "20261123_07"
down_revision = "20261121_06"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "voice_analyses",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("ticker", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("call_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("overall_sentiment", sa.String(length=16), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("stress_score", sa.Float(), nullable=False, server_default="0.3"),
        sa.Column("valence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("arousal", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("multimodal_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("tone_mismatch", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("mismatch_warning", sa.Text(), nullable=True),
        sa.Column("segments", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_voice_analyses_ticker", "voice_analyses", ["ticker"])


def downgrade() -> None:
    op.drop_index("ix_voice_analyses_ticker", table_name="voice_analyses")
    op.drop_table("voice_analyses")
