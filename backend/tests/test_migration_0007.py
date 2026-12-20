"""Migration 0007 (Knowledge Base catalog): guard, preflight and round trip.

These tests downgrade and upgrade the dedicated test database only, and always
return it to head so later tests see the full schema.
"""

from __future__ import annotations

import importlib.util
import uuid

import pytest
from alembic import command
from sqlalchemy import text

from backend.app.db.session import get_engine
from backend.tests.migration_helpers import (
    ROOT,
    alembic_config,
    assert_test_database_at,
    head_revision,
)

NEW_TECHNOLOGY_COLUMNS = {
    "last_verified_at",
    "source_url",
    "info_status",
    "aliases",
    "search_vector",
}


def _technology_columns() -> set[str]:
    with get_engine().connect() as connection:
        return set(
            connection.execute(
                text(
                    "select column_name from information_schema.columns "
                    "where table_schema = 'knowledge_base' "
                    "and table_name = 'technologies'"
                )
            ).scalars()
        )


def _insert_technology(category_id: uuid.UUID, name: str, slug: str) -> None:
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "insert into knowledge_base.technologies "
                "(category_id, name, slug, description, technology_type) "
                "values (:category, :name, :slug, 'text', 'Framework')"
            ),
            {"category": category_id, "name": name, "slug": slug},
        )


def _insert_category(name: str) -> uuid.UUID:
    category_id = uuid.uuid4()
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "insert into knowledge_base.technology_categories (id, name) "
                "values (:id, :name)"
            ),
            {"id": category_id, "name": name},
        )
    return category_id


def _migration_0007_module():
    path = ROOT / "alembic" / "versions" / "0007_knowledge_base_catalog.py"
    spec = importlib.util.spec_from_file_location("migration_0007_module", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0007_follows_0006_and_the_catalog_columns_exist() -> None:
    module = _migration_0007_module()
    assert (module.revision, module.down_revision) == ("0007", "0006")
    assert NEW_TECHNOLOGY_COLUMNS <= _technology_columns()


def test_0007_downgrade_guard_requires_maintenance_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _migration_0007_module()
    monkeypatch.delenv("ALLOW_DESTRUCTIVE_DOWNGRADE", raising=False)
    # The guard is the first statement, so nothing touches the database.
    with pytest.raises(RuntimeError, match="Refusing to downgrade 0007"):
        module.downgrade()
    assert_test_database_at(head_revision())
    assert NEW_TECHNOLOGY_COLUMNS <= _technology_columns()


def test_0007_round_trip_preserves_existing_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    config = alembic_config()
    try:
        command.downgrade(config, "0006")
        assert_test_database_at("0006")
        assert not (NEW_TECHNOLOGY_COLUMNS & _technology_columns())

        category_id = _insert_category("Backend")
        _insert_technology(category_id, "Alpha", "alpha")

        command.upgrade(config, "0007")
        assert_test_database_at("0007")
        assert NEW_TECHNOLOGY_COLUMNS <= _technology_columns()
        with get_engine().connect() as connection:
            row = connection.execute(
                text(
                    "select info_status, aliases::text, search_vector is not null "
                    "from knowledge_base.technologies where slug = 'alpha'"
                )
            ).one()
        assert row == ("DRAFT", "[]", True)  # defaults + generated vector
    finally:
        command.upgrade(config, "head")
    assert_test_database_at(head_revision())


def test_0007_preflight_rejects_case_insensitive_duplicate_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    config = alembic_config()
    try:
        command.downgrade(config, "0006")
        category_id = _insert_category("Backend")
        _insert_technology(category_id, "Dup", "dup-one")
        _insert_technology(category_id, "DUP", "dup-two")

        with pytest.raises(RuntimeError, match="duplicate names"):
            command.upgrade(config, "0007")
        # The refusal happens before any DDL and the revision stays at 0006.
        assert_test_database_at("0006")
        assert not (NEW_TECHNOLOGY_COLUMNS & _technology_columns())

        with get_engine().begin() as connection:
            connection.execute(
                text("delete from knowledge_base.technologies where slug = 'dup-two'")
            )
        command.upgrade(config, "0007")
        assert_test_database_at("0007")
    finally:
        command.upgrade(config, "head")
    assert_test_database_at(head_revision())
