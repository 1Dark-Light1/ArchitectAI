"""Knowledge Base seed guard: manual edits never stay SEED-managed.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-19

Triggers keep the SEED/MANUAL ownership honest for every writer (admin API,
SQL, scripts):

* a row that is created or changed outside the seed importer cannot be (or
  remain) ``SEED`` on ``technologies`` and ``technology_relations``;
* any insert, update or delete of a technology's version or documentation row
  hands that technology to ``MANUAL``, so the importer stops synchronizing it.

The importer switches the guard off for its own transaction with
``set_config('knowledge_base.seed_import', 'on', true)``.  This protects
against accidental overwrites; it is not a security boundary (any database
user can set the same variable).  Explicitly changing a row from ``MANUAL`` to
``SEED`` is still allowed: it is the deliberate way to hand a row to the seed.

The alembic env guard already limits this migration to the dedicated
test/E2E databases.
"""

from __future__ import annotations

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MAINTENANCE_ENV = "ALLOW_DESTRUCTIVE_DOWNGRADE"

_STATEMENTS = (
    """
    CREATE FUNCTION knowledge_base.seed_import_active() RETURNS boolean
    LANGUAGE sql STABLE AS $$
        SELECT coalesce(current_setting('knowledge_base.seed_import', true), '') = 'on'
    $$
    """,
    """
    CREATE FUNCTION knowledge_base.guard_seed_row() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF knowledge_base.seed_import_active() OR NEW.managed_by <> 'SEED' THEN
            RETURN NEW;
        END IF;
        IF TG_OP = 'INSERT' THEN
            NEW.managed_by = 'MANUAL';
        ELSIF OLD.managed_by = 'SEED'
              AND (to_jsonb(NEW) - 'updated_at' - 'search_vector')
                  IS DISTINCT FROM (to_jsonb(OLD) - 'updated_at' - 'search_vector') THEN
            NEW.managed_by = 'MANUAL';
        END IF;
        RETURN NEW;
    END
    $$
    """,
    """
    CREATE FUNCTION knowledge_base.hand_technology_to_manual() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF knowledge_base.seed_import_active() THEN
            RETURN NULL;
        END IF;
        IF TG_OP IN ('UPDATE', 'DELETE') THEN
            UPDATE knowledge_base.technologies SET managed_by = 'MANUAL'
            WHERE id = OLD.technology_id AND managed_by = 'SEED';
        END IF;
        IF TG_OP IN ('INSERT', 'UPDATE') THEN
            UPDATE knowledge_base.technologies SET managed_by = 'MANUAL'
            WHERE id = NEW.technology_id AND managed_by = 'SEED';
        END IF;
        RETURN NULL;
    END
    $$
    """,
    """
    CREATE TRIGGER trg_technologies_seed_guard
    BEFORE INSERT OR UPDATE ON knowledge_base.technologies
    FOR EACH ROW EXECUTE FUNCTION knowledge_base.guard_seed_row()
    """,
    """
    CREATE TRIGGER trg_technology_relations_seed_guard
    BEFORE INSERT OR UPDATE ON knowledge_base.technology_relations
    FOR EACH ROW EXECUTE FUNCTION knowledge_base.guard_seed_row()
    """,
    """
    CREATE TRIGGER trg_technology_versions_seed_guard
    AFTER INSERT OR UPDATE OR DELETE ON knowledge_base.technology_versions
    FOR EACH ROW EXECUTE FUNCTION knowledge_base.hand_technology_to_manual()
    """,
    """
    CREATE TRIGGER trg_technology_documentation_seed_guard
    AFTER INSERT OR UPDATE OR DELETE ON knowledge_base.technology_documentation
    FOR EACH ROW EXECUTE FUNCTION knowledge_base.hand_technology_to_manual()
    """,
)

_DOWNGRADE = (
    "DROP TRIGGER trg_technology_documentation_seed_guard "
    "ON knowledge_base.technology_documentation",
    "DROP TRIGGER trg_technology_versions_seed_guard "
    "ON knowledge_base.technology_versions",
    "DROP TRIGGER trg_technology_relations_seed_guard "
    "ON knowledge_base.technology_relations",
    "DROP TRIGGER trg_technologies_seed_guard ON knowledge_base.technologies",
    "DROP FUNCTION knowledge_base.hand_technology_to_manual()",
    "DROP FUNCTION knowledge_base.guard_seed_row()",
    "DROP FUNCTION knowledge_base.seed_import_active()",
)


def upgrade() -> None:
    bind = op.get_bind()
    for statement in _STATEMENTS:
        bind.exec_driver_sql(statement)


def downgrade() -> None:
    if os.environ.get(_MAINTENANCE_ENV) != "1":
        raise RuntimeError(
            "Refusing to downgrade 0009 without maintenance mode: it removes "
            "the protection that keeps manual Knowledge Base edits from being "
            f"overwritten by the seed. Set {_MAINTENANCE_ENV}=1 deliberately."
        )
    bind = op.get_bind()
    for statement in _DOWNGRADE:
        bind.exec_driver_sql(statement)
