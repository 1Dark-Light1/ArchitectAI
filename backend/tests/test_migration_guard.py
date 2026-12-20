"""Unit tests for the global Alembic migration guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from backend.app.db.migration_guard import (
    UnsafeMigrationTarget,
    assert_primary_permission,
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


@pytest.mark.parametrize("url", ["postgresql+psycopg://u:p@127.0.0.1:5432/other"])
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


def _primary_env(tmp_path: Path, *, content: bytes = b"PGDMP\x01rest") -> dict[str, str]:
    backup = tmp_path / "bd.dump"
    backup.write_bytes(content)
    return {
        "ALLOW_PRIMARY_MIGRATION": "1",
        "MIGRATION_DB_NAME": "architectai_bd",
        "PRIMARY_BACKUP_PATH": str(backup),
    }


def test_primary_database_needs_its_own_opt_in(tmp_path: Path) -> None:
    # The test/E2E permission never unlocks the working database.
    with pytest.raises(UnsafeMigrationTarget, match="ALLOW_PRIMARY_MIGRATION"):
        assert_migration_target_allowed(
            WORKING_URL,
            environ={"ALLOW_TEST_MIGRATIONS": "1", "MIGRATION_DB_NAME": "architectai_bd"},
        )
    env = _primary_env(tmp_path)
    assert assert_migration_target_allowed(WORKING_URL, environ=env).database == "architectai_bd"
    assert_connected_database(make_url(WORKING_URL), "architectai_bd", environ=env)


def test_primary_opt_in_requires_matching_name_and_real_backup(tmp_path: Path) -> None:
    env = _primary_env(tmp_path)
    with pytest.raises(UnsafeMigrationTarget, match="MIGRATION_DB_NAME"):
        assert_primary_permission({**env, "MIGRATION_DB_NAME": "architectai_test"})
    with pytest.raises(UnsafeMigrationTarget, match="PRIMARY_BACKUP_PATH"):
        assert_primary_permission({**env, "PRIMARY_BACKUP_PATH": str(tmp_path / "missing")})
    with pytest.raises(UnsafeMigrationTarget, match="not a pg_dump"):
        assert_primary_permission(_primary_env(tmp_path, content=b"plain text"))


def test_primary_opt_in_keeps_local_host_and_connected_db_checks(tmp_path: Path) -> None:
    env = _primary_env(tmp_path)
    with pytest.raises(UnsafeMigrationTarget, match="local"):
        assert_migration_target_allowed(
            "postgresql+psycopg://u:p@db.example.com:5432/architectai_bd", environ=env
        )
    with pytest.raises(UnsafeMigrationTarget, match="connected to"):
        assert_connected_database(make_url(WORKING_URL), "architectai_test", environ=env)
    # A primary opt-in does not unlock test databases either.
    with pytest.raises(UnsafeMigrationTarget, match="ALLOW_TEST_MIGRATIONS"):
        assert_migration_target_allowed(TEST_URL, environ=env)
