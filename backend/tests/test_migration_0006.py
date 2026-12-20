"""Migration 0006 schema and online-migration checks.

These tests run only against the pytest test database (``architectai_test``).
The rehearsal test is opt-in because it downgrades/upgrades the schema.
"""

from __future__ import annotations

import importlib.util
import os
import uuid

import pytest
from alembic import command
from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.app.db.migration_guard import UnsafeMigrationTarget
from backend.app.db.repositories import operations as operations_repo
from backend.app.db.repositories import projects as projects_repo
from backend.app.db.session import get_engine, session_scope
from backend.tests.database_guard import resolve_safe_database_url
from backend.tests.migration_helpers import (
    ROOT,
    alembic_config,
    assert_test_database_at,
    head_revision,
    known_revisions,
)

REHEARSAL = os.environ.get("RUN_MIGRATION_0006_REHEARSAL") == "1"


def _assert_test_database() -> None:
    with get_engine().connect() as connection:
        database = connection.execute(text("select current_database()")).scalar_one()
        revision = connection.execute(
            text("select version_num from public.alembic_version")
        ).scalar_one()
    assert database == "architectai_test", f"Unexpected database: {database!r}"
    assert revision == head_revision(), f"Unexpected revision: {revision!r}"


def _column() -> dict:
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "select table_schema || '.' || table_name || '.' || column_name, "
                "data_type, is_nullable, column_default "
                "from information_schema.columns "
                "where (table_schema, table_name, column_name) in ("
                "('workflow','workflow_runs','run_lock_generation'),"
                "('workflow','background_operations','lock_generation'),"
                "('workflow','background_operations','execution_attempt'),"
                "('workflow','background_operations','run_lock_generation'),"
                "('workflow','background_operations','action_finished_at'),"
                "('workflow','background_operations','action_outcome'),"
                "('workflow','background_operations','action_lock_generation'),"
                "('workflow','background_operations','action_execution_attempt'),"
                "('workflow','background_operations','action_run_lock_generation'),"
                "('workflow','background_operations','contention_attempts'),"
                "('workflow','background_operations','lock_wait_started_at'),"
                "('workflow','background_operations','action_heartbeat_at'),"
                "('workflow','background_operations','acknowledged_unknown_at'),"
                "('workflow','background_operations','acknowledged_unknown_by'),"
                "('workflow','background_operations','acknowledgement'),"
                "('workflow','background_operations','last_classification'),"
                "('workflow','workflow_substage_executions','execution_attempt'),"
                "('workflow','workflow_substage_executions','provider_attempt_id'),"
                "('results','stage_result_versions','source_operation_id')"
                ")"
            )
        ).all()
    return {
        row[0]: {
            "data_type": row[1],
            "is_nullable": row[2],
            "column_default": row[3],
        }
        for row in rows
    }


def _indexes() -> dict[str, dict]:
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "select n.nspname || '.' || c.relname as index_name, "
                "i.indisunique, i.indisvalid, "
                "pg_get_expr(i.indpred, i.indrelid) as predicate "
                "from pg_index i "
                "join pg_class c on c.oid = i.indexrelid "
                "join pg_namespace n on n.oid = c.relnamespace "
                "where n.nspname in ('workflow','results')"
            )
        ).all()
    return {
        row[0]: {
            "unique": bool(row[1]),
            "valid": bool(row[2]),
            "predicate": row[3],
        }
        for row in rows
    }


def _index_columns(index_name: str) -> list[str]:
    with get_engine().connect() as connection:
        return list(
            connection.execute(
                text(
                    "select a.attname "
                    "from pg_index i "
                    "join pg_class c on c.oid = i.indexrelid "
                    "join pg_namespace n on n.oid = c.relnamespace "
                    "join unnest(string_to_array(i.indkey::text, ' ')) "
                    "with ordinality as keys(attnum_text, ord) on true "
                    "join pg_attribute a on a.attrelid = i.indrelid "
                    "and a.attnum = keys.attnum_text::int "
                    "where n.nspname || '.' || c.relname = :name "
                    "order by keys.ord"
                ),
                {"name": index_name},
            ).scalars()
        )


def _migration_module():
    path = ROOT / "alembic" / "versions" / "0006_executor_reliability_hardening.py"
    spec = importlib.util.spec_from_file_location("migration_0006_test_module", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed_run_stage() -> tuple[uuid.UUID, uuid.UUID]:
    """Seed a legacy run without using 0006-aware ORM columns.

    The rehearsal test runs this helper while the database is downgraded to
    0005, so the run and stage rows must be inserted with SQL that only uses
    the pre-0006 shape.
    """
    with session_scope() as session:
        user = projects_repo.get_or_create_user(
            session, email=f"migration-{uuid.uuid4()}@example.com"
        )
        project = projects_repo.create_project(
            session,
            owner_id=user.id,
            name=f"Migration test {uuid.uuid4()}",
        )
        description = projects_repo.add_description(
            session,
            project_id=project.id,
            content="Legacy migration fixture.",
            created_by=user.id,
        )
        user_id = user.id
        project_id = project.id
        description_id = description.id

    run_id = uuid.uuid4()
    stage_id = uuid.uuid4()
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "insert into workflow.workflow_runs "
                "(id, project_id, started_by, status, retention_mode, "
                "project_description_id, approval_mode, config_snapshot) "
                "values (:id, :project_id, :started_by, 'PENDING', "
                "'STANDARD', :description_id, 'AUTOMATIC', '{}'::jsonb)"
            ),
            {
                "id": run_id,
                "project_id": project_id,
                "started_by": user_id,
                "description_id": description_id,
            },
        )
        connection.execute(
            text(
                "insert into workflow.workflow_stage_executions "
                "(id, workflow_run_id, stage_key, execution_order, status, "
                "execution_revision, approval_status) "
                "values (:id, :run_id, 'PROJECT_ANALYSIS', 1, 'PENDING', 1, "
                "'NOT_REQUIRED')"
            ),
            {"id": stage_id, "run_id": run_id},
        )
    return run_id, stage_id


def _create_operation(run_id: uuid.UUID, *, stage_key: str = "PROJECT_ANALYSIS") -> uuid.UUID:
    with session_scope() as session:
        operation = operations_repo.create_operation(
            session,
            request_key=f"migration-test:{uuid.uuid4()}",
            request_hash="migration-test",
            run_id=run_id,
            operation_type="EDIT_STAGE",
            stage_key=stage_key,
            log_queued=False,
        )
        return operation.operation_id


def _set_operation_status(operation_id: uuid.UUID, status: str) -> None:
    with session_scope() as session:
        session.execute(
            text(
                "update workflow.background_operations set status = :status "
                "where operation_id = :operation_id"
            ),
            {"status": status, "operation_id": operation_id},
        )


def _insert_substage(
    stage_id: uuid.UUID,
    *,
    key: str,
    operation_id: uuid.UUID | None,
    execution_attempt: int = 1,
) -> None:
    with session_scope() as session:
        session.execute(
            text(
                "insert into workflow.workflow_substage_executions "
                "(stage_execution_id, substage_key, execution_revision, "
                "attempt_number, status, operation_id, execution_attempt) "
                "values (:stage_id, :key, 1, 1, 'COMPLETED', :operation_id, "
                ":execution_attempt)"
            ),
            {
                "stage_id": stage_id,
                "key": key,
                "operation_id": operation_id,
                "execution_attempt": execution_attempt,
            },
        )


def test_stage1_compatibility_preflight() -> None:
    with get_engine().connect() as connection:
        version = connection.execute(
            text("select current_setting('server_version_num')::int")
        ).scalar_one()
        assert version >= 130000
        assert connection.execute(
            text("select to_regprocedure('gen_random_uuid()') is not null")
        ).scalar_one()
        assert connection.execute(
            text("select to_regprocedure('hashtextextended(text,bigint)') is not null")
        ).scalar_one()
        lock_columns = set(
            connection.execute(
                text(
                    "select attname from pg_attribute "
                    "where attrelid = 'pg_catalog.pg_locks'::regclass "
                    "and attname in ('classid','objid','objsubid')"
                )
            ).scalars()
        )
        assert lock_columns == {"classid", "objid", "objsubid"}


def test_stage1_revision_and_columns() -> None:
    _assert_test_database()
    columns = _column()

    assert columns["workflow.workflow_runs.run_lock_generation"]["is_nullable"] == "NO"
    assert columns["workflow.workflow_runs.run_lock_generation"]["column_default"] == "0"

    assert columns["workflow.background_operations.lock_generation"]["is_nullable"] == "NO"
    assert columns["workflow.background_operations.execution_attempt"]["is_nullable"] == "NO"
    assert columns["workflow.background_operations.execution_attempt"]["column_default"] == "1"
    assert columns["workflow.background_operations.run_lock_generation"]["is_nullable"] == "YES"
    assert columns["workflow.background_operations.action_finished_at"]["is_nullable"] == "YES"
    assert columns["workflow.background_operations.action_outcome"]["data_type"] == "character varying"
    assert columns["workflow.background_operations.contention_attempts"]["is_nullable"] == "NO"
    assert columns["workflow.background_operations.acknowledgement"]["data_type"] == "jsonb"

    assert columns["workflow.workflow_substage_executions.execution_attempt"]["is_nullable"] == "NO"
    assert columns["workflow.workflow_substage_executions.execution_attempt"]["column_default"] == "1"
    assert columns["workflow.workflow_substage_executions.provider_attempt_id"]["is_nullable"] == "NO"
    assert "gen_random_uuid()" in (
        columns["workflow.workflow_substage_executions.provider_attempt_id"]["column_default"]
        or ""
    )
    assert columns["results.stage_result_versions.source_operation_id"]["is_nullable"] == "YES"


def test_stage1_checkpoint_indexes_and_old_constraint_removed() -> None:
    indexes = _indexes()

    assert "workflow.uq_substage_execution_attempt" not in indexes

    assert indexes["workflow.uq_substage_legacy_attempt"]["unique"]
    assert indexes["workflow.uq_substage_legacy_attempt"]["valid"]
    assert "operation_id IS NULL" in indexes["workflow.uq_substage_legacy_attempt"]["predicate"]

    assert indexes["workflow.uq_substage_operation_attempt"]["unique"]
    assert indexes["workflow.uq_substage_operation_attempt"]["valid"]
    assert "operation_id IS NOT NULL" in indexes["workflow.uq_substage_operation_attempt"]["predicate"]
    assert _index_columns("workflow.uq_substage_operation_attempt") == [
        "operation_id",
        "execution_attempt",
        "stage_execution_id",
        "substage_key",
        "execution_revision",
        "attempt_number",
    ]

    assert indexes["workflow.uq_substage_provider_attempt_id"]["unique"]
    assert indexes["workflow.uq_substage_provider_attempt_id"]["valid"]

    assert indexes["results.uq_result_versions_source_operation"]["unique"]
    assert indexes["results.uq_result_versions_source_operation"]["valid"]
    assert "source_operation_id IS NOT NULL" in indexes["results.uq_result_versions_source_operation"]["predicate"]

    for name in (
        "workflow.idx_background_operations_run_id",
        "workflow.idx_background_operations_status_heartbeat",
        "workflow.idx_background_operations_ack_user",
        "results.idx_result_versions_source_operation",
    ):
        assert indexes[name]["valid"], name


def test_stage1_foreign_keys_and_checks_are_validated() -> None:
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "select n.nspname || '.' || c.relname as table_name, con.conname, "
                "con.contype, con.convalidated "
                "from pg_constraint con "
                "join pg_class c on c.oid = con.conrelid "
                "join pg_namespace n on n.oid = c.relnamespace "
                "where con.conname in ("
                "'fk_background_operations_ack_user',"
                "'fk_result_versions_source_operation',"
                "'chk_background_operations_lock_generation',"
                "'chk_background_operations_execution_attempt',"
                "'chk_background_operations_contention',"
                "'chk_workflow_runs_run_lock_generation',"
                "'chk_substage_execution_attempt_positive'"
                ")"
            )
        ).all()
    by_name = {row[1]: row for row in rows}
    for name in (
        "fk_background_operations_ack_user",
        "fk_result_versions_source_operation",
    ):
        assert by_name[name][2] == "f"
        assert by_name[name][3] is True
    for name in (
        "chk_background_operations_lock_generation",
        "chk_background_operations_execution_attempt",
        "chk_background_operations_contention",
        "chk_workflow_runs_run_lock_generation",
        "chk_substage_execution_attempt_positive",
    ):
        assert by_name[name][2] == "c"
        assert by_name[name][3] is True


def test_migration_timeouts_are_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _migration_module()
    monkeypatch.setenv("MIGRATION_LOCK_TIMEOUT", "7s")
    monkeypatch.setenv("MIGRATION_STATEMENT_TIMEOUT", "42s")
    monkeypatch.setenv("MIGRATION_IDLE_TIMEOUT", "11s")
    with get_engine().connect() as connection:
        module._configure_timeouts(connection)
        assert connection.execute(
            text("select current_setting('lock_timeout')")
        ).scalar_one() == "7s"
        assert connection.execute(
            text("select current_setting('statement_timeout')")
        ).scalar_one() == "42s"
        assert connection.execute(
            text("select current_setting('idle_in_transaction_session_timeout')")
        ).scalar_one() == "11s"


def test_invalid_concurrent_index_is_dropped_and_recreated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _migration_module()
    calls: list[str] = []

    class _Context:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def autocommit_block(self):
            return self

    class _Op:
        def get_context(self):
            return _Context()

        def execute(self, statement):
            calls.append(str(statement))

    monkeypatch.setattr(module, "op", _Op())
    monkeypatch.setattr(module, "_bind", lambda: object())
    monkeypatch.setattr(module, "_index_state", lambda *_args: False)

    module._ensure_concurrent_index(
        "idx_invalid_test",
        "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS idx_invalid_test "
        "ON workflow.workflow_substage_executions (provider_attempt_id)",
    )

    assert len(calls) == 2
    assert "DROP INDEX CONCURRENTLY" in calls[0]
    assert "CREATE UNIQUE INDEX CONCURRENTLY" in calls[1]


def test_partial_unique_indexes_enforce_operation_and_legacy_keys() -> None:
    run_id, stage_id = _seed_run_stage()

    first_op = _create_operation(run_id)
    _set_operation_status(first_op, "SUCCEEDED")
    second_op = _create_operation(run_id)
    _set_operation_status(second_op, "SUCCEEDED")

    _insert_substage(stage_id, key="ANALYSIS", operation_id=first_op)
    with pytest.raises(IntegrityError):
        _insert_substage(stage_id, key="ANALYSIS", operation_id=first_op)

    # Cross-operation duplicate of the old key is allowed by the new identity.
    _insert_substage(stage_id, key="ANALYSIS", operation_id=second_op)

    _insert_substage(stage_id, key="GENERATION", operation_id=None)
    with pytest.raises(IntegrityError):
        _insert_substage(stage_id, key="GENERATION", operation_id=None)


def test_downgrade_requires_maintenance_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A downgrade from head is refused by the newest revision's guard first;
    # the 0006 guard itself is covered by the next test.
    monkeypatch.delenv("ALLOW_DESTRUCTIVE_DOWNGRADE", raising=False)
    _assert_test_database()
    with pytest.raises(RuntimeError, match="maintenance"):
        command.downgrade(alembic_config(), "0005")
    assert_test_database_at(head_revision())
    assert _indexes()["workflow.uq_substage_operation_attempt"]["valid"]


def test_0006_downgrade_guard_itself_requires_maintenance_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _migration_module()
    monkeypatch.delenv("ALLOW_DESTRUCTIVE_DOWNGRADE", raising=False)
    with pytest.raises(RuntimeError, match="Refusing to downgrade 0006"):
        module._require_maintenance_mode()
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    module._require_maintenance_mode()  # permitted when explicitly enabled


def test_0006_database_guard_needs_primary_opt_in_for_working_db(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    module = _migration_module()

    class _Bind:
        def __init__(self, name: str) -> None:
            self.name = name

        def execute(self, _statement):
            name = self.name

            class _Result:
                def scalar_one(self) -> str:
                    return name

            return _Result()

    for name in ("architectai_test", "architectai_e2e"):
        module._assert_allowed_database(_Bind(name))  # unchanged test/E2E path
    with pytest.raises(RuntimeError, match="restricted"):
        module._assert_allowed_database(_Bind("other"))

    working = _Bind("architectai_bd")
    for variable in ("ALLOW_PRIMARY_MIGRATION", "PRIMARY_BACKUP_PATH"):
        monkeypatch.delenv(variable, raising=False)
    with pytest.raises(UnsafeMigrationTarget, match="ALLOW_PRIMARY_MIGRATION"):
        module._assert_allowed_database(working)  # off by default
    monkeypatch.setenv("ALLOW_PRIMARY_MIGRATION", "1")
    monkeypatch.setenv("MIGRATION_DB_NAME", "architectai_test")
    with pytest.raises(UnsafeMigrationTarget, match="MIGRATION_DB_NAME"):
        module._assert_allowed_database(working)
    monkeypatch.setenv("MIGRATION_DB_NAME", "architectai_bd")
    with pytest.raises(UnsafeMigrationTarget, match="PRIMARY_BACKUP_PATH"):
        module._assert_allowed_database(working)
    fake = tmp_path / "not-a-dump.sql"
    fake.write_text("-- plain SQL, not pg_dump custom format")
    monkeypatch.setenv("PRIMARY_BACKUP_PATH", str(fake))
    with pytest.raises(UnsafeMigrationTarget, match="custom-format"):
        module._assert_allowed_database(working)
    backup = tmp_path / "bd.dump"
    backup.write_bytes(b"PGDMP-backup")
    monkeypatch.setenv("PRIMARY_BACKUP_PATH", str(backup))
    module._assert_allowed_database(working)  # all three conditions met


def test_downgrade_guard_rejects_duplicate_legacy_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id, stage_id = _seed_run_stage()
    first_op = _create_operation(run_id)
    _set_operation_status(first_op, "SUCCEEDED")
    second_op = _create_operation(run_id)
    _set_operation_status(second_op, "SUCCEEDED")

    # New identity permits this cross-operation duplicate of the old key.
    _insert_substage(stage_id, key="ANALYSIS", operation_id=first_op)
    _insert_substage(stage_id, key="ANALYSIS", operation_id=second_op)

    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    with pytest.raises(RuntimeError, match="duplicate legacy"):
        command.downgrade(alembic_config(), "0005")

    assert_test_database_at(head_revision())
    assert _indexes()["workflow.uq_substage_operation_attempt"]["valid"]


def test_orm_metadata_matches_head_schema() -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import backend.app.db.models  # noqa: F401
    from backend.app.db.base import Base

    with get_engine().connect() as connection:
        diff = compare_metadata(
            MigrationContext.configure(
                connection,
                opts={"include_schemas": True, "compare_type": True},
            ),
            Base.metadata,
        )
    assert diff == []


def test_stage1_e2e_schema_readonly() -> None:
    values = dotenv_values(ROOT / ".env")
    e2e_url = values.get("E2E_DATABASE_URL") or os.environ.get("E2E_DATABASE_URL")
    working_url = values.get("DATABASE_URL")
    test_url = values.get("TEST_DATABASE_URL")
    if not e2e_url or not working_url:
        pytest.skip("E2E_DATABASE_URL/DATABASE_URL is not configured")
    target = resolve_safe_database_url(
        role="e2e",
        database_url=e2e_url,
        working_url=working_url,
        environment="e2e",
        other_urls=(test_url,),
    )
    from sqlalchemy import create_engine

    engine = create_engine(target)
    try:
        with engine.connect() as connection:
            assert connection.execute(
                text("select current_database()")
            ).scalar_one() == "architectai_e2e"
            e2e_revision = connection.execute(
                text("select version_num from public.alembic_version")
            ).scalar_one()
            columns = set(
                connection.execute(
                    text(
                        "select table_name || '.' || column_name "
                        "from information_schema.columns "
                        "where (table_schema, table_name, column_name) in ("
                        "('workflow','workflow_runs','run_lock_generation'),"
                        "('workflow','background_operations','execution_attempt'),"
                        "('workflow','workflow_substage_executions','provider_attempt_id'),"
                        "('results','stage_result_versions','source_operation_id')"
                        ")"
                    )
                ).scalars()
            )
            assert columns == {
                "workflow_runs.run_lock_generation",
                "background_operations.execution_attempt",
                "workflow_substage_executions.provider_attempt_id",
                "stage_result_versions.source_operation_id",
            }
            invalid = connection.execute(
                text(
                    "select count(*) from pg_index i "
                    "join pg_class c on c.oid = i.indexrelid "
                    "join pg_namespace n on n.oid = c.relnamespace "
                    "where n.nspname in ('workflow','results') "
                    "and not i.indisvalid"
                )
            ).scalar_one()
            assert invalid == 0
    finally:
        engine.dispose()

    # The 0006 schema checks above hold at every later revision. The revision
    # itself must be a known one; being behind head only means the E2E database
    # still has to be migrated by its owner (``migrate_stage1 --role e2e``).
    assert e2e_revision in known_revisions(), f"Unknown revision: {e2e_revision!r}"
    if e2e_revision != head_revision():
        pytest.skip(
            f"architectai_e2e is at {e2e_revision}, head is {head_revision()}: "
            "run `python -m backend.scripts.migrate_stage1 --role e2e`."
        )


@pytest.mark.skipif(not REHEARSAL, reason="set RUN_MIGRATION_0006_REHEARSAL=1")
def test_stage1_downgrade_upgrade_rehearsal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    _assert_test_database()
    config = alembic_config()

    try:
        command.downgrade(config, "0005")
        assert_test_database_at("0005")

        command.upgrade(config, "0006")
        assert_test_database_at("0006")
    finally:
        # Later revisions (and later tests) expect the database at head.
        command.upgrade(config, "head")
    assert_test_database_at(head_revision())

    # The schema assertions above cover the upgraded shape; this test only
    # proves the guarded downgrade/upgrade path is repeatable on a clean DB.


@pytest.mark.skipif(not REHEARSAL, reason="set RUN_MIGRATION_0006_REHEARSAL=1")
def test_stage1_legacy_backfill_and_partial_steps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    _assert_test_database()
    config = alembic_config()
    try:
        command.downgrade(config, "0005")
        assert_test_database_at("0005")

        _, stage_id = _seed_run_stage()
        row_ids = [uuid.uuid4(), uuid.uuid4()]
        with get_engine().begin() as connection:
            for row_id, key in zip(row_ids, ("ANALYSIS", "GENERATION")):
                connection.execute(
                    text(
                        "insert into workflow.workflow_substage_executions "
                        "(id, stage_execution_id, substage_key, "
                        "execution_revision, attempt_number, status) "
                        "values (:id, :stage_id, :key, 1, 1, 'COMPLETED')"
                    ),
                    {"id": row_id, "stage_id": stage_id, "key": key},
                )

        # Simulate a partially applied 0006: add only the new columns/defaults
        # and backfill one of the two rows. The migration must finish the rest.
        with get_engine().begin() as connection:
            connection.execute(
                text(
                    "alter table workflow.workflow_substage_executions "
                    "add column execution_attempt integer"
                )
            )
            connection.execute(
                text(
                    "alter table workflow.workflow_substage_executions "
                    "alter column execution_attempt set default 1"
                )
            )
            connection.execute(
                text(
                    "alter table workflow.workflow_substage_executions "
                    "add column provider_attempt_id uuid"
                )
            )
            connection.execute(
                text(
                    "alter table workflow.workflow_substage_executions "
                    "alter column provider_attempt_id set default gen_random_uuid()"
                )
            )
            connection.execute(
                text(
                    "update workflow.workflow_substage_executions "
                    "set execution_attempt = 1, provider_attempt_id = gen_random_uuid() "
                    "where id = :id"
                ),
                {"id": row_ids[0]},
            )

        command.upgrade(config, "0006")
        assert_test_database_at("0006")

        with get_engine().connect() as connection:
            rows = connection.execute(
                text(
                    "select execution_attempt, provider_attempt_id "
                    "from workflow.workflow_substage_executions "
                    "where id in (:first, :second)"
                ),
                {"first": row_ids[0], "second": row_ids[1]},
            ).all()
        assert len(rows) == 2
        assert all(row[0] == 1 for row in rows)
        assert all(row[1] is not None for row in rows)
        assert len({row[1] for row in rows}) == 2

        indexes = _indexes()
        assert "workflow.uq_substage_execution_attempt" not in indexes
        assert indexes["workflow.uq_substage_operation_attempt"]["valid"]
        assert indexes["workflow.uq_substage_legacy_attempt"]["valid"]
    finally:
        command.upgrade(config, "head")
    assert_test_database_at(head_revision())
