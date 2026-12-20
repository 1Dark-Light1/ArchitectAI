"""Knowledge Base retrieval snapshots and the run's knowledge mode.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-19

* ``workflow.workflow_runs.knowledge_mode`` (baseline | retrieval |
  full_catalog), default ``baseline``: existing runs never used the Knowledge
  Base, so the default is also the truth for them.
* ``workflow.retrieval_snapshots``: the exact Knowledge Base context a stage
  was given (full JSON, SHA-256, algorithm version, catalog fingerprint).  A
  snapshot is immutable: a trigger rejects any change except marking it
  superseded once, and at most one active snapshot exists per run and stage.

The alembic env guard limits this migration to the dedicated test/E2E
databases.  The downgrade deletes recorded snapshots, so it needs
``ALLOW_DESTRUCTIVE_DOWNGRADE=1``.
"""

from __future__ import annotations

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MAINTENANCE_ENV = "ALLOW_DESTRUCTIVE_DOWNGRADE"

_STATEMENTS = (
    """
    ALTER TABLE workflow.workflow_runs
        ADD COLUMN knowledge_mode varchar(20) NOT NULL DEFAULT 'baseline',
        ADD CONSTRAINT chk_workflow_runs_knowledge_mode
            CHECK (knowledge_mode IN ('baseline', 'retrieval', 'full_catalog'))
    """,
    """
    CREATE TABLE workflow.retrieval_snapshots (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        run_id uuid NOT NULL,
        stage_key varchar(40) NOT NULL,
        mode varchar(20) NOT NULL,
        algorithm_version varchar(40) NOT NULL,
        catalog_fingerprint varchar(64) NOT NULL,
        content_sha256 varchar(64) NOT NULL,
        token_estimate integer NOT NULL,
        snapshot jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        superseded_at timestamptz,
        CONSTRAINT fk_retrieval_snapshots_run FOREIGN KEY (run_id)
            REFERENCES workflow.workflow_runs (id) ON DELETE CASCADE,
        CONSTRAINT chk_retrieval_snapshots_mode
            CHECK (mode IN ('retrieval', 'full_catalog')),
        CONSTRAINT chk_retrieval_snapshots_sha CHECK (length(content_sha256) = 64),
        CONSTRAINT chk_retrieval_snapshots_fingerprint
            CHECK (length(catalog_fingerprint) = 64),
        CONSTRAINT chk_retrieval_snapshots_tokens CHECK (token_estimate >= 0),
        CONSTRAINT chk_retrieval_snapshots_json
            CHECK (jsonb_typeof(snapshot) = 'object'),
        CONSTRAINT chk_retrieval_snapshots_superseded
            CHECK (superseded_at IS NULL OR superseded_at >= created_at)
    )
    """,
    """
    CREATE UNIQUE INDEX uq_retrieval_snapshots_active
        ON workflow.retrieval_snapshots (run_id, stage_key)
        WHERE superseded_at IS NULL
    """,
    "CREATE INDEX idx_retrieval_snapshots_run ON workflow.retrieval_snapshots (run_id)",
    """
    CREATE FUNCTION workflow.retrieval_snapshot_immutable() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.superseded_at IS NOT NULL
           OR (to_jsonb(NEW) - 'superseded_at') IS DISTINCT FROM (to_jsonb(OLD) - 'superseded_at') THEN
            RAISE EXCEPTION 'retrieval snapshots are immutable (only superseding once is allowed)'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END
    $$
    """,
    """
    CREATE TRIGGER trg_retrieval_snapshots_immutable
    BEFORE UPDATE ON workflow.retrieval_snapshots
    FOR EACH ROW EXECUTE FUNCTION workflow.retrieval_snapshot_immutable()
    """,
)

_DOWNGRADE = (
    "DROP TRIGGER trg_retrieval_snapshots_immutable ON workflow.retrieval_snapshots",
    "DROP FUNCTION workflow.retrieval_snapshot_immutable()",
    "DROP TABLE workflow.retrieval_snapshots",
    "ALTER TABLE workflow.workflow_runs DROP CONSTRAINT chk_workflow_runs_knowledge_mode",
    "ALTER TABLE workflow.workflow_runs DROP COLUMN knowledge_mode",
)


def upgrade() -> None:
    bind = op.get_bind()
    for statement in _STATEMENTS:
        bind.exec_driver_sql(statement)


def downgrade() -> None:
    if os.environ.get(_MAINTENANCE_ENV) != "1":
        raise RuntimeError(
            "Refusing to downgrade 0010 without maintenance mode: it deletes the "
            "recorded retrieval snapshots that make experiments reproducible. "
            f"Set {_MAINTENANCE_ENV}=1 deliberately."
        )
    bind = op.get_bind()
    for statement in _DOWNGRADE:
        bind.exec_driver_sql(statement)
