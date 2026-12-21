"""Add ask_ai_messages table for persistent Ask AI chat history."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_ask_ai_history"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create ask_ai_messages table with tenant, user, and scope indexes."""
    op.create_table(
        "ask_ai_messages",
        sa.Column("message_id", sa.String(length=64), primary_key=True),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("username", sa.String(length=128), nullable=False),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=True),
        sa.Column("job_id", sa.String(length=128), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_ask_ai_messages_tenant_id", "ask_ai_messages", ["tenant_id"]
    )
    op.create_index(
        "ix_ask_ai_messages_username", "ask_ai_messages", ["username"]
    )
    op.create_index("ix_ask_ai_messages_scope", "ask_ai_messages", ["scope"])
    op.create_index("ix_ask_ai_messages_run_id", "ask_ai_messages", ["run_id"])
    op.create_index("ix_ask_ai_messages_job_id", "ask_ai_messages", ["job_id"])


def downgrade() -> None:
    """Drop ask_ai_messages table."""
    op.drop_table("ask_ai_messages")
