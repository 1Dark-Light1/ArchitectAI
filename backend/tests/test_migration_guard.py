"""Unit tests for the global Alembic migration guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from backend.app.db.migration_guard import (
    UnsafeMigrationTarget,
    assert_connected_database,
    assert_migration_target_allowed,
)

ROOT = Path(__file__).resolve().parents[2]
TEST_URL = "postgresql+psycopg://user:pass@127.0.0.1:5432/architectai_test"
E2E_URL = "postgresql+psycopg://user:pass@127.0.0.1:5432/architectai_e2e"
WORKING_URL = "postgresql+psycopg://user:pass@127.0.0.1:5432/architectai_bd"


def _env(database: str = "architectai_test", *, allow: str = "1") -> dict[str, str]:
    return {"ALLOW_TEST_MIGRATIONS": allow, "MIGRATION_DB_NAME": database}


def test_accepts_test_and_e2e_targets() -> None:
    assert assert_migration_target_allowed(TEST_URL, environ=_env()).database == "architectai_test"
    assert (
        assert_migration_target_allowed(
            E2E_URL, environ=_env("architectai_e2e")
        ).database
        == "architectai_e2e"
    )


@pytest.mark.parametrize("url", [WORKING_URL, "postgresql+psycopg://u:p@127.0.0.1:5432/other"])
def test_rejects_non_test_database_url(url: str) -> None:
    with pytest.raises(UnsafeMigrationTarget, match="only"):
        assert_migration_target_allowed(url, environ=_env())


def test_requires_explicit_permission() -> None:
    with pytest.raises(UnsafeMigrationTarget, match="ALLOW_TEST_MIGRATIONS"):
        assert_migration_target_allowed(TEST_URL, environ=_env(allow="0"))
    with pytest.raises(UnsafeMigrationTarget, match="ALLOW_TEST_MIGRATIONS"):
        assert_migration_target_allowed(TEST_URL, environ={})


def test_requires_matching_target_name() -> None:
    with pytest.raises(UnsafeMigrationTarget, match="MIGRATION_DB_NAME"):
        assert_migration_target_allowed(TEST_URL, environ=_env("architectai_e2e"))


def test_rejects_non_local_host() -> None:
    with pytest.raises(UnsafeMigrationTarget, match="local"):
        assert_migration_target_allowed(
            "postgresql+psycopg://u:p@db.example.com:5432/architectai_test",
            environ=_env(),
        )


def test_connected_database_mismatch_and_working_db_are_rejected() -> None:
    parsed = make_url(TEST_URL)
    with pytest.raises(UnsafeMigrationTarget, match="connected to"):
        assert_connected_database(parsed, "architectai_bd", environ=_env())
    other = make_url("postgresql+psycopg://u:p@127.0.0.1:5432/other")
    with pytest.raises(UnsafeMigrationTarget, match="not allowed"):
        assert_connected_database(other, "other", environ=_env())


def test_env_guard_calls_precede_run_migrations() -> None:
    source = (ROOT / "alembic" / "env.py").read_text(encoding="utf-8")
    online = source[source.index("def run_migrations_online") :]
    first_migration_call = online.index("context.run_migrations()")
    assert online.index("assert_migration_target_allowed") < first_migration_call
    assert online.index("assert_connected_database") < first_migration_call

    offline = source[source.index("def run_migrations_offline") : source.index("def run_migrations_online")]
    assert offline.index("assert_migration_target_allowed") < offline.index("context.run_migrations()")
