"""Knowledge Base ownership marker: seed-managed vs manually managed rows.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19

``managed_by`` tells the seed importer which rows it may synchronize.  The
default is ``MANUAL`` so every existing row, and every row created outside the
importer (admin API, SQL), is never overwritten.  Only rows the importer itself
creates are marked ``SEED``.

The alembic env guard already limits this migration to the dedicated
test/E2E databases.
"""

from __future__ import annotations

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MAINTENANCE_ENV = "ALLOW_DESTRUCTIVE_DOWNGRADE"


def _configure_timeouts(bind) -> None:
    for setting, env_name, default in (
        ("lock_timeout", "MIGRATION_LOCK_TIMEOUT", "5s"),
        ("statement_timeout", "MIGRATION_STATEMENT_TIMEOUT", "300s"),
    ):
        bind.execute(
            sa.text("select set_config(:setting, :value, true)"),
            {"setting": setting, "value": os.environ.get(env_name, default)},
        )


def upgrade() -> None:
    _configure_timeouts(op.get_bind())
    for table, constraint in (
        ("technologies", "chk_technologies_managed_by"),
        ("technology_relations", "chk_technology_relations_managed_by"),
    ):
        op.execute(
            f"ALTER TABLE knowledge_base.{table} "
            "ADD COLUMN managed_by character varying(10) NOT NULL DEFAULT 'MANUAL', "
            f"ADD CONSTRAINT {constraint} CHECK "
            "(managed_by IN ('SEED', 'MANUAL'))"
        )


def downgrade() -> None:
    if os.environ.get(_MAINTENANCE_ENV) != "1":
        raise RuntimeError(
            "Refusing to downgrade 0008 without maintenance mode: it drops the "
            f"seed/manual ownership marker. Set {_MAINTENANCE_ENV}=1 deliberately."
        )
    for table, constraint in (
        ("technology_relations", "chk_technology_relations_managed_by"),
        ("technologies", "chk_technologies_managed_by"),
    ):
        op.execute(
            f"ALTER TABLE knowledge_base.{table} "
            f"DROP CONSTRAINT {constraint}, DROP COLUMN managed_by"
        )
