"""Add hashed rotating refresh credentials to revocable sessions."""

import sqlalchemy as sa

from alembic import op

revision = "0012_refresh_sessions"
down_revision = "0011_private_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("auth_sessions", sa.Column("refresh_hash", sa.String(64)))
    for name in ("refresh_expires_at", "refresh_idle_expires_at"):
        op.add_column("auth_sessions", sa.Column(name, sa.DateTime(timezone=True)))
    op.create_table("used_refresh_tokens",
                    sa.Column("token_hash", sa.String(64), primary_key=True),
                    sa.Column("session_id", sa.String(36), sa.ForeignKey("auth_sessions.id"), nullable=False),
                    sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_used_refresh_tokens_session_id", "used_refresh_tokens", ["session_id"])


def downgrade():
    op.drop_table("used_refresh_tokens")
    for name in ("refresh_idle_expires_at", "refresh_expires_at", "refresh_hash"):
        op.drop_column("auth_sessions", name)
