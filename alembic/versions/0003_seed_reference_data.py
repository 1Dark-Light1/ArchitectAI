"""Seed reference data (roles, default settings).

Idempotent: uses ON CONFLICT DO NOTHING so it can run on databases that were
initialised before migrations were introduced.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO auth.roles (name, description) VALUES
            ('ADMIN', 'Administrator with access to system management'),
            ('USER', 'Standard application user')
        ON CONFLICT (name) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO system.system_settings (setting_key, setting_value, description)
        VALUES (
            'workflow.approval_mode',
            '"AUTOMATIC"'::jsonb,
            'Default approval mode for new workflow runs'
        )
        ON CONFLICT (setting_key) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM system.system_settings "
        "WHERE setting_key = 'workflow.approval_mode'"
    )
    op.execute(
        """
        DELETE FROM auth.roles r
        WHERE r.name IN ('ADMIN', 'USER')
          AND NOT EXISTS (SELECT 1 FROM auth.user_roles ur WHERE ur.role_id = r.id)
        """
    )
