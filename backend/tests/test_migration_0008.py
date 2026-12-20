"""Migration 0008 (managed_by ownership marker): guard and round trip."""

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


def _managed_by_columns() -> set[str]:
    with get_engine().connect() as connection:
        return set(
            connection.execute(
                text(
                    "select table_name from information_schema.columns "
                    "where table_schema = 'knowledge_base' "
                    "and column_name = 'managed_by'"
                )
            ).scalars()
        )


def _module():
    path = ROOT / "alembic" / "versions" / "0008_knowledge_base_managed_by.py"
    spec = importlib.util.spec_from_file_location("migration_0008_module", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0008_follows_0007_and_adds_the_marker_to_both_tables() -> None:
    module = _module()
    assert (module.revision, module.down_revision) == ("0008", "0007")
    assert _managed_by_columns() == {"technologies", "technology_relations"}


def test_0008_downgrade_guard_requires_maintenance_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ALLOW_DESTRUCTIVE_DOWNGRADE", raising=False)
    with pytest.raises(RuntimeError, match="Refusing to downgrade 0008"):
        _module().downgrade()
    assert_test_database_at(head_revision())


def test_0008_round_trip_marks_existing_rows_as_manual(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    config = alembic_config()
    category_id = uuid.uuid4()
    try:
        command.downgrade(config, "0007")
        assert_test_database_at("0007")
        assert _managed_by_columns() == set()
        with get_engine().begin() as connection:
            connection.execute(
                text(
                    "insert into knowledge_base.technology_categories (id, name) "
                    "values (:id, 'Backend')"
                ),
                {"id": category_id},
            )
            connection.execute(
                text(
                    "insert into knowledge_base.technologies "
                    "(category_id, name, slug, description, technology_type) "
                    "values (:category, 'Alpha', 'alpha', 'text', 'Framework')"
                ),
                {"category": category_id},
            )
        command.upgrade(config, "0008")
        assert_test_database_at("0008")
        with get_engine().connect() as connection:
            value = connection.execute(
                text(
                    "select managed_by from knowledge_base.technologies "
                    "where slug = 'alpha'"
                )
            ).scalar_one()
        # Pre-existing rows are never assumed to be seed-owned.
        assert value == "MANUAL"
    finally:
        command.upgrade(config, "head")
    assert_test_database_at(head_revision())


def _seed_summary():
    from backend.app.db.session import session_scope
    from backend.app.services.knowledge_import import (
        DEFAULT_CATALOG_PATH,
        import_catalog,
        load_catalog,
    )

    with session_scope() as session:
        return import_catalog(session, load_catalog(DEFAULT_CATALOG_PATH))


def test_importer_on_empty_then_on_populated_pre_0008_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.app.db.session import reset_engine
    from backend.app.services.knowledge_import import (
        DEFAULT_CATALOG_PATH,
        load_catalog,
    )

    catalog = load_catalog(DEFAULT_CATALOG_PATH)
    slugs = {item.slug for item in catalog.technologies}
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    config = alembic_config()

    # Empty database at head: everything is created and owned by the seed.
    first = _seed_summary()
    assert first.technologies_created == len(slugs)
    assert first.relations_created == len(catalog.relations)
    with get_engine().connect() as connection:
        owners = set(
            connection.execute(
                text("select managed_by from knowledge_base.technologies")
            ).scalars()
        )
    assert owners == {"SEED"}

    try:
        # A database that was populated before 0008 gets the marker afterwards.
        command.downgrade(config, "0007")
        with get_engine().begin() as connection:
            # Simulate a partial catalog: three technologies are missing.
            connection.execute(
                text(
                    "delete from knowledge_base.technologies "
                    "where slug in ('python', 'go', 'rust')"
                )
            )
        command.upgrade(config, "0008")
        reset_engine()  # drop pooled connections that cached the old column set

        second = _seed_summary()
        # Existing rows were never claimed by the seed: all MANUAL, untouched.
        assert sorted(second.technologies_skipped_manual) == sorted(
            slugs - {"python", "go", "rust"}
        )
        assert second.technologies_updated == 0
        assert second.technologies_unchanged == 0
        assert second.technologies_skipped_reviewed == []
        # Only the missing technologies and their relations are (re)created.
        assert second.technologies_created == 3
        touching_missing = [
            item
            for item in catalog.relations
            if {item.source, item.target} & {"python", "go", "rust"}
        ]
        assert second.relations_created == len(touching_missing)
        assert second.relations_updated == 0
        assert second.relations_skipped_manual == len(catalog.relations) - len(
            touching_missing
        )
        with get_engine().connect() as connection:
            owner_counts = dict(
                connection.execute(
                    text(
                        "select managed_by, count(*) from knowledge_base.technologies "
                        "group by managed_by"
                    )
                ).all()
            )
        assert owner_counts == {"MANUAL": len(slugs) - 3, "SEED": 3}

        third = _seed_summary()  # and the next run is a no-op
        assert third.technologies_created == 0
        assert third.technologies_updated == 0
        assert third.relations_created == 0
        assert third.relations_updated == 0
    finally:
        command.upgrade(config, "head")
        reset_engine()
    assert_test_database_at(head_revision())
