"""Executor reliability hardening: fencing, attempts and checkpoints.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13

This migration is intentionally restricted to the dedicated test/E2E
databases.  ``architectai_bd`` is allowed only through the explicit primary
opt-in of ``backend.app.db.migration_guard`` (permission + pg_dump backup).
"""

from __future__ import annotations

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from backend.app.db.migration_guard import PRIMARY_DATABASE, assert_primary_permission

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ALLOWED_DATABASES = frozenset({"architectai_test", "architectai_e2e"})
_MIN_SERVER_VERSION = 130000
_BATCH_SIZE = 5000
_MAINTENANCE_ENV = "ALLOW_DESTRUCTIVE_DOWNGRADE"


def _bind():
    return op.get_bind()


def _configure_timeouts(bind) -> None:
    """Bound DDL/lock waits; values are configurable for larger databases."""
    settings = (
        ("lock_timeout", os.environ.get("MIGRATION_LOCK_TIMEOUT", "5s")),
        (
            "statement_timeout",
            os.environ.get("MIGRATION_STATEMENT_TIMEOUT", "300s"),
        ),
        (
            "idle_in_transaction_session_timeout",
            os.environ.get("MIGRATION_IDLE_TIMEOUT", "60s"),
        ),
    )
    for setting, value in settings:
        bind.execute(
            sa.text("select set_config(:setting, :value, false)"),
            {"setting": setting, "value": value},
        )


def _require_maintenance_mode() -> None:
    if os.environ.get(_MAINTENANCE_ENV) != "1":
        raise RuntimeError(
            "Refusing to downgrade 0006 without maintenance mode. "
            f"Set {_MAINTENANCE_ENV}=1 and stop application writes first."
        )


def _lock_downgrade_tables(bind) -> None:
    # One lock for the whole downgrade keeps the unique-index transition
    # atomic and prevents concurrent checkpoint writes from creating
    # duplicates while the old unique constraint is being restored.
    bind.execute(
        sa.text(
            "LOCK TABLE workflow.workflow_substage_executions, "
            "workflow.background_operations, workflow.workflow_runs, "
            "results.stage_result_versions IN ACCESS EXCLUSIVE MODE"
        )
    )


def _current_database(bind) -> str:
    return bind.execute(sa.text("select current_database()")).scalar_one()


def _assert_allowed_database(bind) -> None:
    database = _current_database(bind)
    if database == PRIMARY_DATABASE:
        assert_primary_permission()
        return
    if database not in _ALLOWED_DATABASES:
        raise RuntimeError(
            "Migration 0006 is restricted to architectai_test or "
            f"architectai_e2e; current database is {database!r}."
        )


def _preflight(bind) -> None:
    _assert_allowed_database(bind)

    version = bind.execute(
        sa.text("select current_setting('server_version_num')::int")
    ).scalar_one()
    if version < _MIN_SERVER_VERSION:
        raise RuntimeError(
            "Migration 0006 requires PostgreSQL 13 or newer "
            f"(server_version_num={version})."
        )

    for signature in ("gen_random_uuid()", "hashtextextended(text,bigint)"):
        present = bind.execute(
            sa.text("select to_regprocedure(:signature) is not null"),
            {"signature": signature},
        ).scalar_one()
        if not present:
            raise RuntimeError(
                f"Required PostgreSQL function is unavailable: {signature}"
            )

    lock_columns = set(
        bind.execute(
            sa.text(
                "select attname from pg_attribute "
                "where attrelid = 'pg_catalog.pg_locks'::regclass "
                "and attname in ('classid', 'objid', 'objsubid')"
            )
        ).scalars()
    )
    if lock_columns != {"classid", "objid", "objsubid"}:
        raise RuntimeError(
            "pg_locks does not expose classid/objid/objsubid; "
            "advisory-lock fencing cannot be implemented."
        )


def _column_exists(bind, schema: str, table: str, column: str) -> bool:
    return (
        bind.execute(
            sa.text(
                "select 1 from information_schema.columns "
                "where table_schema = :schema "
                "and table_name = :table "
                "and column_name = :column"
            ),
            {"schema": schema, "table": table, "column": column},
        ).first()
        is not None
    )


def _constraint_exists(bind, schema: str, table: str, name: str) -> bool:
    return (
        bind.execute(
            sa.text(
                "select 1 from pg_constraint "
                "where conrelid = to_regclass(:relation) "
                "and conname = :name"
            ),
            {"relation": f"{schema}.{table}", "name": name},
        ).first()
        is not None
    )


def _index_state(bind, schema: str, name: str) -> bool | None:
    row = bind.execute(
        sa.text(
            "select i.indisvalid "
            "from pg_index i "
            "join pg_class c on c.oid = i.indexrelid "
            "join pg_namespace n on n.oid = c.relnamespace "
            "where n.nspname = :schema and c.relname = :name"
        ),
        {"schema": schema, "name": name},
    ).first()
    return None if row is None else bool(row[0])


def _ensure_concurrent_index(name: str, ddl: str, schema: str = "workflow") -> None:
    state = _index_state(_bind(), schema, name)
    if state is False:
        with op.get_context().autocommit_block():
            op.execute(f'DROP INDEX CONCURRENTLY IF EXISTS "{schema}"."{name}"')
        state = None
    if state is None:
        with op.get_context().autocommit_block():
            op.execute(ddl)


def _add_check_not_valid(
    *,
    schema: str,
    table: str,
    name: str,
    expression: str,
) -> None:
    if not _constraint_exists(_bind(), schema, table, name):
        op.execute(
            f'ALTER TABLE "{schema}"."{table}" '
            f'ADD CONSTRAINT "{name}" CHECK ({expression}) NOT VALID'
        )
    op.execute(
        f'ALTER TABLE "{schema}"."{table}" VALIDATE CONSTRAINT "{name}"'
    )


def _drop_check_if_exists(schema: str, table: str, name: str) -> None:
    if _constraint_exists(_bind(), schema, table, name):
        op.execute(
            f'ALTER TABLE "{schema}"."{table}" DROP CONSTRAINT "{name}"'
        )


def _backfill(
    *,
    schema: str,
    table: str,
    column: str,
    value_sql: str,
    predicate: str = "IS NULL",
) -> None:
    """Backfill in committed batches so a large table stays writable."""
    while True:
        with op.get_context().autocommit_block():
            result = op.get_bind().execute(
                sa.text(
                    f'UPDATE "{schema}"."{table}" SET "{column}" = {value_sql} '
                    f'WHERE "{column}" {predicate} '
                    f'AND id IN ('
                    f'  SELECT id FROM "{schema}"."{table}" '
                    f'  WHERE "{column}" {predicate} '
                    f'  ORDER BY id LIMIT :batch'
                    f')'
                ),
                {"batch": _BATCH_SIZE},
            )
            updated = result.rowcount
        if not updated:
            break


def upgrade() -> None:
    bind = _bind()
    _preflight(bind)
    _configure_timeouts(bind)

    # ------------------------------------------------------------------
    # Add columns (idempotent, online where possible).
    # ------------------------------------------------------------------
    op.execute(
        "ALTER TABLE workflow.workflow_runs "
        "ADD COLUMN IF NOT EXISTS run_lock_generation bigint "
        "NOT NULL DEFAULT 0"
    )
    _add_check_not_valid(
        schema="workflow",
        table="workflow_runs",
        name="chk_workflow_runs_run_lock_generation",
        expression="run_lock_generation >= 0",
    )

    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS lock_generation bigint "
        "NOT NULL DEFAULT 0"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS execution_attempt integer "
        "NOT NULL DEFAULT 1"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS run_lock_generation bigint"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS action_finished_at timestamptz"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS action_outcome varchar(32)"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS action_lock_generation bigint"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS action_execution_attempt integer"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS action_run_lock_generation bigint"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS contention_attempts integer "
        "NOT NULL DEFAULT 0"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS lock_wait_started_at timestamptz"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS action_heartbeat_at timestamptz"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS acknowledged_unknown_at timestamptz"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS acknowledged_unknown_by uuid"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS acknowledgement jsonb"
    )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "ADD COLUMN IF NOT EXISTS last_classification varchar(32)"
    )
    for name, expression in (
        (
            "chk_background_operations_lock_generation",
            "lock_generation >= 0",
        ),
        (
            "chk_background_operations_execution_attempt",
            "execution_attempt > 0",
        ),
        (
            "chk_background_operations_contention",
            "contention_attempts >= 0",
        ),
    ):
        _add_check_not_valid(
            schema="workflow",
            table="background_operations",
            name=name,
            expression=expression,
        )

    op.execute(
        "ALTER TABLE workflow.workflow_substage_executions "
        "ADD COLUMN IF NOT EXISTS execution_attempt integer"
    )
    op.execute(
        "ALTER TABLE workflow.workflow_substage_executions "
        "ADD COLUMN IF NOT EXISTS provider_attempt_id uuid"
    )
    op.execute(
        "ALTER TABLE workflow.workflow_substage_executions "
        "ALTER COLUMN execution_attempt SET DEFAULT 1"
    )
    op.execute(
        "ALTER TABLE workflow.workflow_substage_executions "
        "ALTER COLUMN provider_attempt_id SET DEFAULT gen_random_uuid()"
    )

    op.execute(
        "ALTER TABLE results.stage_result_versions "
        "ADD COLUMN IF NOT EXISTS source_operation_id uuid"
    )

    # ------------------------------------------------------------------
    # Backfill in batches.
    # ------------------------------------------------------------------
    _backfill(
        schema="workflow",
        table="workflow_substage_executions",
        column="execution_attempt",
        value_sql="1",
        predicate="IS NULL",
    )
    _backfill(
        schema="workflow",
        table="workflow_substage_executions",
        column="provider_attempt_id",
        value_sql="gen_random_uuid()",
        predicate="IS NULL",
    )

    # ------------------------------------------------------------------
    # CHECK NOT VALID -> VALIDATE -> SET NOT NULL.
    # ------------------------------------------------------------------
    _add_check_not_valid(
        schema="workflow",
        table="workflow_substage_executions",
        name="chk_substage_execution_attempt_not_null",
        expression="execution_attempt IS NOT NULL",
    )
    op.execute(
        "ALTER TABLE workflow.workflow_substage_executions "
        "ALTER COLUMN execution_attempt SET NOT NULL"
    )
    _drop_check_if_exists(
        "workflow",
        "workflow_substage_executions",
        "chk_substage_execution_attempt_not_null",
    )
    _add_check_not_valid(
        schema="workflow",
        table="workflow_substage_executions",
        name="chk_substage_execution_attempt_positive",
        expression="execution_attempt > 0",
    )

    _add_check_not_valid(
        schema="workflow",
        table="workflow_substage_executions",
        name="chk_substage_provider_attempt_not_null",
        expression="provider_attempt_id IS NOT NULL",
    )
    op.execute(
        "ALTER TABLE workflow.workflow_substage_executions "
        "ALTER COLUMN provider_attempt_id SET NOT NULL"
    )
    _drop_check_if_exists(
        "workflow",
        "workflow_substage_executions",
        "chk_substage_provider_attempt_not_null",
    )

    # ------------------------------------------------------------------
    # Concurrent indexes.
    # ------------------------------------------------------------------
    _ensure_concurrent_index(
        "uq_substage_provider_attempt_id",
        "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS "
        "uq_substage_provider_attempt_id "
        "ON workflow.workflow_substage_executions (provider_attempt_id)",
    )
    _ensure_concurrent_index(
        "uq_substage_legacy_attempt",
        "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS "
        "uq_substage_legacy_attempt "
        "ON workflow.workflow_substage_executions "
        "(stage_execution_id, substage_key, execution_revision, attempt_number) "
        "WHERE operation_id IS NULL",
    )
    _ensure_concurrent_index(
        "uq_substage_operation_attempt",
        "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS "
        "uq_substage_operation_attempt "
        "ON workflow.workflow_substage_executions "
        "(operation_id, execution_attempt, stage_execution_id, "
        "substage_key, execution_revision, attempt_number) "
        "WHERE operation_id IS NOT NULL",
    )
    _ensure_concurrent_index(
        "idx_background_operations_run_id",
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
        "idx_background_operations_run_id "
        "ON workflow.background_operations (run_id)",
    )
    _ensure_concurrent_index(
        "idx_background_operations_status_heartbeat",
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
        "idx_background_operations_status_heartbeat "
        "ON workflow.background_operations (status, action_heartbeat_at)",
    )
    _ensure_concurrent_index(
        "idx_background_operations_ack_user",
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
        "idx_background_operations_ack_user "
        "ON workflow.background_operations (acknowledged_unknown_by) "
        "WHERE acknowledged_unknown_by IS NOT NULL",
    )
    _ensure_concurrent_index(
        "uq_result_versions_source_operation",
        "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS "
        "uq_result_versions_source_operation "
        "ON results.stage_result_versions "
        "(stage_execution_id, source_operation_id) "
        "WHERE source_operation_id IS NOT NULL",
        schema="results",
    )
    _ensure_concurrent_index(
        "idx_result_versions_source_operation",
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
        "idx_result_versions_source_operation "
        "ON results.stage_result_versions (source_operation_id) "
        "WHERE source_operation_id IS NOT NULL",
        schema="results",
    )

    # ------------------------------------------------------------------
    # Foreign keys: NOT VALID -> VALIDATE (no long write lock).
    # ------------------------------------------------------------------
    if not _constraint_exists(
        _bind(),
        "workflow",
        "background_operations",
        "fk_background_operations_ack_user",
    ):
        op.execute(
            "ALTER TABLE workflow.background_operations "
            "ADD CONSTRAINT fk_background_operations_ack_user "
            "FOREIGN KEY (acknowledged_unknown_by) "
            "REFERENCES auth.users (id) ON DELETE SET NULL NOT VALID"
        )
    op.execute(
        "ALTER TABLE workflow.background_operations "
        "VALIDATE CONSTRAINT fk_background_operations_ack_user"
    )

    if not _constraint_exists(
        _bind(),
        "results",
        "stage_result_versions",
        "fk_result_versions_source_operation",
    ):
        op.execute(
            "ALTER TABLE results.stage_result_versions "
            "ADD CONSTRAINT fk_result_versions_source_operation "
            "FOREIGN KEY (source_operation_id) "
            "REFERENCES workflow.background_operations (operation_id) "
            "ON DELETE SET NULL NOT VALID"
        )
    op.execute(
        "ALTER TABLE results.stage_result_versions "
        "VALIDATE CONSTRAINT fk_result_versions_source_operation"
    )

    # Replace the old unique constraint only after both new indexes exist.
    if _constraint_exists(
        _bind(),
        "workflow",
        "workflow_substage_executions",
        "uq_substage_execution_attempt",
    ):
        op.drop_constraint(
            "uq_substage_execution_attempt",
            "workflow_substage_executions",
            schema="workflow",
            type_="unique",
        )


def downgrade() -> None:
    bind = _bind()
    _assert_allowed_database(bind)
    _require_maintenance_mode()
    _configure_timeouts(bind)
    _lock_downgrade_tables(bind)

    # Refuse to downgrade while recovery data or cross-operation checkpoint
    # history exists; the old unique constraint cannot represent it.
    if _column_exists(bind, "workflow", "background_operations", "lock_generation"):
        if bind.execute(
            sa.text(
                "select 1 from workflow.background_operations "
                "where status in ('RUNNING', 'RECOVERY_REQUIRED') limit 1"
            )
        ).first():
            raise RuntimeError(
                "Refusing to downgrade 0006: active or recovery operations exist."
            )
        if bind.execute(
            sa.text(
                "select 1 from workflow.background_operations "
                "where lock_generation > 0 "
                "or execution_attempt > 1 "
                "or action_finished_at is not null "
                "or acknowledged_unknown_at is not null "
                "or last_classification is not null limit 1"
            )
        ).first():
            raise RuntimeError(
                "Refusing to downgrade 0006: operation fencing/attempt history exists."
            )
    if _column_exists(bind, "workflow", "workflow_runs", "run_lock_generation"):
        if bind.execute(
            sa.text(
                "select 1 from workflow.workflow_runs "
                "where run_lock_generation > 0 limit 1"
            )
        ).first():
            raise RuntimeError(
                "Refusing to downgrade 0006: run fencing generations exist."
            )
    if _column_exists(
        bind, "results", "stage_result_versions", "source_operation_id"
    ):
        if bind.execute(
            sa.text(
                "select 1 from results.stage_result_versions "
                "where source_operation_id is not null limit 1"
            )
        ).first():
            raise RuntimeError(
                "Refusing to downgrade 0006: operation-linked result versions exist."
            )
    if _column_exists(
        bind, "workflow", "workflow_substage_executions", "execution_attempt"
    ):
        if bind.execute(
            sa.text(
                "select 1 from workflow.workflow_substage_executions "
                "group by stage_execution_id, substage_key, execution_revision, "
                "attempt_number having count(*) > 1 limit 1"
            )
        ).first():
            raise RuntimeError(
                "Refusing to downgrade 0006: duplicate legacy checkpoint keys exist."
            )

    # Restore the old unique constraint FIRST. The tables are locked, so no
    # concurrent writer can insert a duplicate between the guard and this DDL.
    if not _constraint_exists(
        _bind(),
        "workflow",
        "workflow_substage_executions",
        "uq_substage_execution_attempt",
    ):
        op.execute(
            "ALTER TABLE workflow.workflow_substage_executions "
            "ADD CONSTRAINT uq_substage_execution_attempt UNIQUE "
            "(stage_execution_id, substage_key, execution_revision, attempt_number)"
        )

    # Now drop the new indexes transactionally while the old constraint is
    # already enforcing uniqueness. No uniqueness gap exists.
    for schema, name in (
        ("results", "uq_result_versions_source_operation"),
        ("results", "idx_result_versions_source_operation"),
        ("workflow", "uq_substage_provider_attempt_id"),
        ("workflow", "uq_substage_operation_attempt"),
        ("workflow", "uq_substage_legacy_attempt"),
        ("workflow", "idx_background_operations_ack_user"),
        ("workflow", "idx_background_operations_status_heartbeat"),
        ("workflow", "idx_background_operations_run_id"),
    ):
        op.execute(f'DROP INDEX IF EXISTS "{schema}"."{name}"')

    for schema, table, name in (
        (
            "workflow",
            "workflow_substage_executions",
            "chk_substage_execution_attempt_positive",
        ),
    ):
        _drop_check_if_exists(schema, table, name)

    if _constraint_exists(
        _bind(),
        "results",
        "stage_result_versions",
        "fk_result_versions_source_operation",
    ):
        op.drop_constraint(
            "fk_result_versions_source_operation",
            "stage_result_versions",
            schema="results",
            type_="foreignkey",
        )
    if _column_exists(
        _bind(), "results", "stage_result_versions", "source_operation_id"
    ):
        op.execute(
            "ALTER TABLE results.stage_result_versions "
            "DROP COLUMN IF EXISTS source_operation_id"
        )

    if _constraint_exists(
        _bind(),
        "workflow",
        "background_operations",
        "fk_background_operations_ack_user",
    ):
        op.drop_constraint(
            "fk_background_operations_ack_user",
            "background_operations",
            schema="workflow",
            type_="foreignkey",
        )

    if _column_exists(
        _bind(), "workflow", "workflow_substage_executions", "provider_attempt_id"
    ):
        op.execute(
            "ALTER TABLE workflow.workflow_substage_executions "
            "DROP COLUMN IF EXISTS provider_attempt_id"
        )
    if _column_exists(
        _bind(), "workflow", "workflow_substage_executions", "execution_attempt"
    ):
        op.execute(
            "ALTER TABLE workflow.workflow_substage_executions "
            "DROP COLUMN IF EXISTS execution_attempt"
        )

    for column in (
        "run_lock_generation",
        "action_finished_at",
        "action_outcome",
        "action_lock_generation",
        "action_execution_attempt",
        "action_run_lock_generation",
        "contention_attempts",
        "lock_wait_started_at",
        "action_heartbeat_at",
        "acknowledged_unknown_at",
        "acknowledged_unknown_by",
        "acknowledgement",
        "last_classification",
    ):
        if _column_exists(
            _bind(), "workflow", "background_operations", column
        ):
            op.execute(
                "ALTER TABLE workflow.background_operations "
                f"DROP COLUMN IF EXISTS {column}"
            )

    if _column_exists(
        _bind(), "workflow", "workflow_runs", "run_lock_generation"
    ):
        op.execute(
            "ALTER TABLE workflow.workflow_runs "
            "DROP COLUMN IF EXISTS run_lock_generation"
        )
