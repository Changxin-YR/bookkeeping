"""add user token version for logout revocation

Revision ID: 0002_user_token_version
Revises: 0001_initial
Create Date: 2026-12-09
"""
from __future__ import annotations

from alembic import op

revision = "0002_user_token_version"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN token_version INT NOT NULL DEFAULT 0")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN token_version")
