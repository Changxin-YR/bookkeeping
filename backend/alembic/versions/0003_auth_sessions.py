"""add per-session token revocation

Revision ID: 0003_auth_sessions
Revises: 0002_user_token_version
Create Date: 2026-12-09
"""
from __future__ import annotations

from alembic import op

revision = "0003_auth_sessions"
down_revision = "0002_user_token_version"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE auth_sessions (
            jti         VARCHAR(64) PRIMARY KEY,
            user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at  TIMESTAMPTZ NOT NULL,
            revoked_at  TIMESTAMPTZ
        )
        """
    )
    op.execute("CREATE INDEX idx_auth_sessions_user ON auth_sessions(user_id)")
    op.execute("CREATE INDEX idx_auth_sessions_expires ON auth_sessions(expires_at)")


def downgrade() -> None:
    op.execute("DROP TABLE auth_sessions")
