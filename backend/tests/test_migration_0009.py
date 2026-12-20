"""Migration 0009 (seed guard triggers): guard and round trip."""

from __future__ import annotations

import importlib.util

import pytest
from alembic import command
from sqlalchemy import text

from backend.app.db.session import get_engine, reset_engine
from backend.tests.migration_helpers import (
    ROOT,
    alembic_config,
    assert_test_database_at,
    head_revision,
)

TRIGGERS = {
    "trg_technologies_seed_guard",
    "trg_technology_relations_seed_guard",
    "trg_technology_versions_seed_guard",
    "trg_technology_documentation_seed_guard",
}


def _triggers() -> set[str]:
    with get_engine().connect() as connection:
        return set(
            connection.execute(
                text(
                    "select tgname from pg_trigger t "
                    "join pg_class c on c.oid = t.tgrelid "
                    "join pg_namespace n on n.oid = c.relnamespace "
                    "where n.nspname = 'knowledge_base' and not t.tgisinternal"
                )
            ).scalars()
        )


def _module():
    path = ROOT / "alembic" / "versions" / "0009_knowledge_base_seed_guard.py"
    spec = importlib.util.spec_from_file_location("migration_0009_module", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0009_follows_0008_and_installs_all_triggers() -> None:
    module = _module()
    assert (module.revision, module.down_revision) == ("0009", "0008")
    assert _triggers() == TRIGGERS


def test_0009_downgrade_guard_requires_maintenance_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ALLOW_DESTRUCTIVE_DOWNGRADE", raising=False)
    with pytest.raises(RuntimeError, match="Refusing to downgrade 0009"):
        _module().downgrade()
    assert _triggers() == TRIGGERS


def test_0009_round_trip_removes_and_restores_the_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    config = alembic_config()
    try:
        command.downgrade(config, "0008")
        assert_test_database_at("0008")
        assert _triggers() == set()
        with get_engine().connect() as connection:
            functions = connection.execute(
                text(
                    "select count(*) from pg_proc p join pg_namespace n "
                    "on n.oid = p.pronamespace where n.nspname = 'knowledge_base'"
                )
            ).scalar_one()
        assert functions == 0
        command.upgrade(config, "0009")
        assert_test_database_at("0009")
        assert _triggers() == TRIGGERS
    finally:
        command.upgrade(config, "head")
        reset_engine()
    assert_test_database_at(head_revision())
