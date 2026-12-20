"""Knowledge Base catalog: provenance columns, aliases and full-text search.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-18

Adds provenance (``source_url``, ``last_verified_at``, ``info_status``), search
aliases, a generated ``search_vector`` with a GIN index and a case-insensitive
uniqueness rule for technology names inside a category.  The knowledge_base
tables are empty before this revision, so the change is additive.

The alembic env guard already limits this migration to the dedicated
test/E2E databases.
"""

from __future__ import annotations

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MAINTENANCE_ENV = "ALLOW_DESTRUCTIVE_DOWNGRADE"
_MIN_SERVER_VERSION = 130000


def _configure_timeouts(bind) -> None:
    """Bound lock/statement waits for this transaction (env-configurable)."""
    for setting, default_env, default in (
        ("lock_timeout", "MIGRATION_LOCK_TIMEOUT", "5s"),
        ("statement_timeout", "MIGRATION_STATEMENT_TIMEOUT", "300s"),
    ):
        bind.execute(
            sa.text("select set_config(:setting, :value, true)"),
            {"setting": setting, "value": os.environ.get(default_env, default)},
        )


def _preflight(bind) -> None:
    """Fail with a clear message before DDL if existing rows would violate 0007."""
    version = int(bind.execute(sa.text("show server_version_num")).scalar_one())
    if version < _MIN_SERVER_VERSION:
        raise RuntimeError(
            f"Migration 0007 requires PostgreSQL 13 or newer; got {version}."
        )
    duplicates = bind.execute(
        sa.text(
            "select category_id, lower(name) from knowledge_base.technologies "
            "group by category_id, lower(name) having count(*) > 1 limit 5"
        )
    ).all()
    if duplicates:
        raise RuntimeError(
            "Migration 0007 refused: technologies with duplicate names "
            "(case-insensitive) in one category exist: "
            + ", ".join(f"{name!r}" for _category, name in duplicates)
            + ". Merge or rename them first."
        )

_SEARCH_VECTOR = (
    "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(aliases::text, '')), 'A') || "
    "setweight(to_tsvector('english', coalesce(technology_type, '')), 'B') || "
    "setweight(to_tsvector('english', coalesce(description, '')), 'C') || "
    "setweight(to_tsvector('english', coalesce(use_cases::text, '') || ' ' || "
    "coalesce(features::text, '')), 'D')"
)


def upgrade() -> None:
    bind = op.get_bind()
    _preflight(bind)
    _configure_timeouts(bind)
    op.execute(
        "ALTER TABLE knowledge_base.technologies "
        "ADD COLUMN last_verified_at timestamp with time zone, "
        "ADD COLUMN source_url text, "
        "ADD COLUMN info_status character varying(20) NOT NULL DEFAULT 'DRAFT', "
        "ADD COLUMN aliases jsonb NOT NULL DEFAULT '[]'::jsonb, "
        "ADD COLUMN search_vector tsvector "
        f"GENERATED ALWAYS AS ({_SEARCH_VECTOR}) STORED"
    )
    op.execute(
        "ALTER TABLE knowledge_base.technologies "
        "ADD CONSTRAINT chk_technologies_info_status CHECK "
        "(info_status IN ('DRAFT', 'VERIFIED', 'NEEDS_REVIEW', 'DEPRECATED')), "
        "ADD CONSTRAINT chk_technologies_aliases CHECK "
        "(jsonb_typeof(aliases) = 'array'), "
        "ADD CONSTRAINT chk_technologies_source_url CHECK "
        "(source_url IS NULL OR length(TRIM(BOTH FROM source_url)) > 0)"
    )
    op.execute(
        "CREATE INDEX idx_technologies_search_vector "
        "ON knowledge_base.technologies USING gin (search_vector)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_technologies_category_lower_name "
        "ON knowledge_base.technologies (category_id, lower(name))"
    )
    op.execute(
        "CREATE INDEX idx_technologies_status_active "
        "ON knowledge_base.technologies (info_status, is_active)"
    )

    op.execute(
        "ALTER TABLE knowledge_base.technology_versions "
        "ADD COLUMN last_verified_at timestamp with time zone, "
        "ADD COLUMN source_url text, "
        "ADD CONSTRAINT chk_technology_versions_source_url CHECK "
        "(source_url IS NULL OR length(TRIM(BOTH FROM source_url)) > 0)"
    )
    op.execute(
        "ALTER TABLE knowledge_base.technology_documentation "
        "ADD COLUMN last_verified_at timestamp with time zone"
    )
    op.execute(
        "ALTER TABLE knowledge_base.technology_relations "
        "ADD COLUMN source_url text, "
        "ADD CONSTRAINT chk_technology_relations_source_url CHECK "
        "(source_url IS NULL OR length(TRIM(BOTH FROM source_url)) > 0)"
    )


def downgrade() -> None:
    if os.environ.get(_MAINTENANCE_ENV) != "1":
        raise RuntimeError(
            "Refusing to downgrade 0007 without maintenance mode: it drops "
            f"catalog provenance data. Set {_MAINTENANCE_ENV}=1 deliberately."
        )
    op.execute(
        "ALTER TABLE knowledge_base.technology_relations "
        "DROP CONSTRAINT chk_technology_relations_source_url, "
        "DROP COLUMN source_url"
    )
    op.execute(
        "ALTER TABLE knowledge_base.technology_documentation "
        "DROP COLUMN last_verified_at"
    )
    op.execute(
        "ALTER TABLE knowledge_base.technology_versions "
        "DROP CONSTRAINT chk_technology_versions_source_url, "
        "DROP COLUMN source_url, DROP COLUMN last_verified_at"
    )
    op.execute("DROP INDEX knowledge_base.idx_technologies_status_active")
    op.execute("DROP INDEX knowledge_base.uq_technologies_category_lower_name")
    op.execute("DROP INDEX knowledge_base.idx_technologies_search_vector")
    op.execute(
        "ALTER TABLE knowledge_base.technologies "
        "DROP CONSTRAINT chk_technologies_source_url, "
        "DROP CONSTRAINT chk_technologies_aliases, "
        "DROP CONSTRAINT chk_technologies_info_status, "
        "DROP COLUMN search_vector, DROP COLUMN aliases, "
        "DROP COLUMN info_status, DROP COLUMN source_url, "
        "DROP COLUMN last_verified_at"
    )
