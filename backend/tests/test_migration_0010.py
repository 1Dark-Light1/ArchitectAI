"""Migration 0010 and snapshot persistence: constraints, immutability, round trip."""

from __future__ import annotations

import importlib.util
import uuid

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from backend import workflow_knowledge as wk
from backend.app.db.models import RetrievalSnapshotRecord, WorkflowRun
from backend.app.db.repositories import retrieval_snapshots as snapshots
from backend.app.db.session import get_engine, reset_engine, session_scope
from backend.tests.migration_helpers import (
    ROOT,
    alembic_config,
    assert_test_database_at,
    head_revision,
)


def _module():
    path = ROOT / "alembic" / "versions" / "0010_retrieval_snapshots.py"
    spec = importlib.util.spec_from_file_location("migration_0010_module", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _snapshot(mode=wk.KnowledgeMode.RETRIEVAL, **updates) -> wk.RetrievalSnapshot:
    entry = wk.KbEntry(
        slug="alpha", name="Alpha", category="Backend", technology_type="Framework",
        description="A framework.", info_status="DRAFT", managed_by="SEED",
        updated_at="2026-12-19T00:00:00+00:00",
    )
    snap = wk.RetrievalSnapshot(
        mode=mode, algorithm_version=wk.RETRIEVAL_ALGORITHM_VERSION,
        params=wk.RetrievalParams(), catalog_fingerprint="a" * 64,
        query_terms=["web"], required_categories=["Backend"], entries=[entry],
        **updates,
    )
    return wk.finalize(snap)


def _make_run() -> uuid.UUID:
    from backend.app.db.models import Project, User

    with session_scope() as session:
        user = User(email=f"{uuid.uuid4().hex[:8]}@example.com", password_hash="x" * 20)
        session.add(user)
        session.flush()
        project = Project(owner_id=user.id, name="p", status="ACTIVE")
        session.add(project)
        session.flush()
        run = WorkflowRun(project_id=project.id, started_by=user.id, status="PENDING")
        session.add(run)
        session.flush()
        return run.id


def test_0010_follows_0009_and_default_mode_is_baseline() -> None:
    module = _module()
    assert (module.revision, module.down_revision) == ("0010", "0009")
    run_id = _make_run()
    with session_scope() as session:
        assert session.get(WorkflowRun, run_id).knowledge_mode == "baseline"


def test_knowledge_mode_only_accepts_known_values() -> None:
    run_id = _make_run()
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            session.get(WorkflowRun, run_id).knowledge_mode = "everything"


def test_snapshot_round_trip_and_reuse() -> None:
    run_id = _make_run()
    snap = _snapshot()
    with session_scope() as session:
        first = snapshots.save(session, run_id, "technology_selection", snap)
        first_id = first.id
    with session_scope() as session:
        again = snapshots.save(session, run_id, "technology_selection", _snapshot())
        assert again.id == first_id  # repeated generation reuses the stored one
        loaded = snapshots.to_snapshot(again)
        assert loaded == snap
        assert loaded.content_sha256 == wk.content_hash(loaded)
        assert len(snapshots.list_for_run(session, run_id)) == 1


def test_baseline_has_no_snapshot() -> None:
    run_id = _make_run()
    baseline = wk.RetrievalSnapshot.model_construct(mode=wk.KnowledgeMode.BASELINE)
    with session_scope() as session:
        with pytest.raises(ValueError):
            snapshots.save(session, run_id, "technology_selection", baseline)


def test_snapshot_rows_are_immutable() -> None:
    run_id = _make_run()
    with session_scope() as session:
        snapshots.save(session, run_id, "technology_selection", _snapshot())
    for statement in (
        "update workflow.retrieval_snapshots set content_sha256 = repeat('b', 64)",
        "update workflow.retrieval_snapshots set snapshot = '{}'::jsonb",
        "update workflow.retrieval_snapshots set mode = 'full_catalog'",
    ):
        with pytest.raises((DBAPIError, IntegrityError)):
            with get_engine().begin() as connection:
                connection.execute(text(statement))
    with session_scope() as session:
        record = snapshots.get_active(session, run_id, "technology_selection")
        assert record.snapshot["content_sha256"] == _snapshot().content_sha256


def test_refresh_supersedes_once_and_keeps_history() -> None:
    run_id = _make_run()
    old = _snapshot()
    new = wk.finalize(old.model_copy(update={"query_terms": ["mobile"]}))
    with session_scope() as session:
        snapshots.save(session, run_id, "technology_selection", old)
        snapshots.refresh(session, run_id, "technology_selection", new)
    with session_scope() as session:
        rows = snapshots.list_for_run(session, run_id)
        assert [r.superseded_at is None for r in rows] == [False, True]
        assert snapshots.to_snapshot(snapshots.get_active(session, run_id, "technology_selection")) == new
    # a superseded row cannot be superseded again or revived
    with pytest.raises((DBAPIError, IntegrityError)):
        with get_engine().begin() as connection:
            connection.execute(
                text("update workflow.retrieval_snapshots set superseded_at = null "
                     "where superseded_at is not null")
            )


def test_only_one_active_snapshot_per_run_and_stage() -> None:
    run_id = _make_run()
    with session_scope() as session:
        snapshots.save(session, run_id, "technology_selection", _snapshot())
    with pytest.raises(IntegrityError):
        with session_scope() as session:
            session.add(
                RetrievalSnapshotRecord(
                    run_id=run_id, stage_key="technology_selection", mode="retrieval",
                    algorithm_version="x", catalog_fingerprint="a" * 64,
                    content_sha256="c" * 64, token_estimate=1, snapshot={},
                )
            )


def test_deleting_a_run_removes_its_snapshots() -> None:
    run_id = _make_run()
    with session_scope() as session:
        snapshots.save(session, run_id, "technology_selection", _snapshot())
    with get_engine().begin() as connection:
        connection.execute(text("delete from workflow.workflow_runs where id = :i"), {"i": run_id})
        left = connection.execute(
            text("select count(*) from workflow.retrieval_snapshots where run_id = :i"), {"i": run_id}
        ).scalar_one()
    assert left == 0


def test_0010_downgrade_guard_requires_maintenance_mode(monkeypatch) -> None:
    monkeypatch.delenv("ALLOW_DESTRUCTIVE_DOWNGRADE", raising=False)
    with pytest.raises(RuntimeError, match="Refusing to downgrade 0010"):
        _module().downgrade()


def test_0010_round_trip(monkeypatch) -> None:
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    config = alembic_config()
    try:
        command.downgrade(config, "0009")
        assert_test_database_at("0009")
        with get_engine().connect() as connection:
            tables = connection.execute(
                text("select count(*) from information_schema.tables where table_name = 'retrieval_snapshots'")
            ).scalar_one()
            columns = connection.execute(
                text("select count(*) from information_schema.columns where column_name = 'knowledge_mode'")
            ).scalar_one()
        assert tables == 0 and columns == 0
        command.upgrade(config, "0010")
        assert_test_database_at("0010")
    finally:
        command.upgrade(config, "head")
        reset_engine()
    assert_test_database_at(head_revision())
