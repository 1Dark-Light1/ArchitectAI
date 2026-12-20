"""Guards for Alembic migration targets.

The guard runs before any migration (including 0005), not only inside 0006.
Only the dedicated test/E2E databases are allowed during Stage 1.  An
explicit permission and matching target database name are required, so a
plain ``alembic upgrade head`` cannot silently migrate the working database.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from sqlalchemy.engine import URL, make_url

ALLOWED_MIGRATION_DATABASES = frozenset({"architectai_test", "architectai_e2e"})
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
PERMISSION_ENV = "ALLOW_TEST_MIGRATIONS"
TARGET_ENV = "MIGRATION_DB_NAME"

# The working database migrates only through its own explicit opt-in, never
# through the test/E2E permission, and only with a pg_dump backup on disk.
PRIMARY_DATABASE = "architectai_bd"
PRIMARY_PERMISSION_ENV = "ALLOW_PRIMARY_MIGRATION"
PRIMARY_BACKUP_ENV = "PRIMARY_BACKUP_PATH"
_PG_DUMP_CUSTOM_MAGIC = b"PGDMP"


class UnsafeMigrationTarget(RuntimeError):
    """Raised when a migration target is not an approved test/E2E database."""


def _environment(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _parsed(database_url: str | URL) -> URL:
    if isinstance(database_url, URL):
        return database_url
    return make_url(database_url)


def _assert_permission(database: str, environ: Mapping[str, str]) -> None:
    if environ.get(PERMISSION_ENV) != "1":
        raise UnsafeMigrationTarget(
            f"Migration refused: set {PERMISSION_ENV}=1 only for an approved "
            "test/E2E database."
        )
    expected = (environ.get(TARGET_ENV) or "").strip()
    if expected not in ALLOWED_MIGRATION_DATABASES:
        raise UnsafeMigrationTarget(
            f"Migration refused: {TARGET_ENV} must name one of "
            f"{sorted(ALLOWED_MIGRATION_DATABASES)}; got {expected!r}."
        )
    if expected != database:
        raise UnsafeMigrationTarget(
            f"Migration refused: target database {database!r} does not match "
            f"{TARGET_ENV}={expected!r}."
        )


def assert_primary_permission(environ: Mapping[str, str] | None = None) -> None:
    """Allow the working database only with its own opt-in and a real backup."""
    env = _environment(environ)
    if env.get(PRIMARY_PERMISSION_ENV) != "1":
        raise UnsafeMigrationTarget(
            f"Migration refused: {PRIMARY_DATABASE!r} needs "
            f"{PRIMARY_PERMISSION_ENV}=1."
        )
    if (env.get(TARGET_ENV) or "").strip() != PRIMARY_DATABASE:
        raise UnsafeMigrationTarget(
            f"Migration refused: {TARGET_ENV} must be {PRIMARY_DATABASE!r}."
        )
    backup = (env.get(PRIMARY_BACKUP_ENV) or "").strip()
    if not backup or not os.path.isfile(backup):
        raise UnsafeMigrationTarget(
            f"Migration refused: {PRIMARY_BACKUP_ENV} must name an existing "
            "pg_dump backup."
        )
    with open(backup, "rb") as handle:
        if handle.read(len(_PG_DUMP_CUSTOM_MAGIC)) != _PG_DUMP_CUSTOM_MAGIC:
            raise UnsafeMigrationTarget(
                f"Migration refused: {PRIMARY_BACKUP_ENV} is not a pg_dump "
                "custom-format backup."
            )


def assert_migration_target_allowed(
    database_url: str | URL,
    *,
    environ: Mapping[str, str] | None = None,
) -> URL:
    """Validate the configured URL before connecting or running migrations."""
    parsed = _parsed(database_url)
    database = (parsed.database or "").strip()
    host = (parsed.host or "").strip().lower()
    if database == PRIMARY_DATABASE:
        if host not in LOCAL_HOSTS:
            raise UnsafeMigrationTarget(
                f"Migration refused: database host must be local; got {host!r}."
            )
        assert_primary_permission(environ)
        return parsed
    if database not in ALLOWED_MIGRATION_DATABASES:
        raise UnsafeMigrationTarget(
            "Migration refused: only "
            f"{sorted(ALLOWED_MIGRATION_DATABASES)} are allowed; got "
            f"{database!r}."
        )
    if host not in LOCAL_HOSTS:
        raise UnsafeMigrationTarget(
            f"Migration refused: database host must be local; got {host!r}."
        )
    _assert_permission(database, _environment(environ))
    return parsed


def assert_connected_database(
    parsed: URL,
    actual_database: str,
    *,
    environ: Mapping[str, str] | None = None,
) -> None:
    """Check the physical database name before running any migration DDL."""
    actual = (actual_database or "").strip()
    configured = (parsed.database or "").strip()
    if actual != configured:
        raise UnsafeMigrationTarget(
            f"Migration refused: connected to {actual!r}, but URL targets "
            f"{configured!r}."
        )
    if actual == PRIMARY_DATABASE:
        assert_primary_permission(environ)
        return
    if actual not in ALLOWED_MIGRATION_DATABASES:
        raise UnsafeMigrationTarget(
            f"Migration refused: connected database {actual!r} is not allowed."
        )
    _assert_permission(actual, _environment(environ))
