"""Guarded Stage 1 migration runner for test/E2E databases only.

This script verifies the physical database name *before* invoking Alembic.
That is important because a working database at revision 0004 would otherwise
receive migration 0005 before 0006's own guard is evaluated.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text, make_url

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.tests.database_guard import (  # noqa: E402
    UnsafeDatabaseConfig,
    resolve_safe_database_url,
)
from backend.tests.migration_helpers import head_revision  # noqa: E402

_ALLOWED = {"test": "architectai_test", "e2e": "architectai_e2e"}


def _target_url(role: str) -> tuple[str, str]:
    variable = "TEST_DATABASE_URL" if role == "test" else "E2E_DATABASE_URL"
    raw = os.environ.get(variable)
    working = os.environ.get("DATABASE_URL")
    other = os.environ.get("E2E_DATABASE_URL" if role == "test" else "TEST_DATABASE_URL")
    environment = "test" if role == "test" else "e2e"
    try:
        resolved = resolve_safe_database_url(
            role=role,  # type: ignore[arg-type]
            database_url=raw,
            working_url=working,
            environment=environment,
            other_urls=(other,),
        )
    except UnsafeDatabaseConfig as exc:
        raise SystemExit(f"Unsafe {role} migration target: {exc}") from exc
    expected = _ALLOWED[role]
    if resolved.database != expected:
        raise SystemExit(
            f"Refusing migration: {variable} resolves to {resolved.database!r}, "
            f"expected {expected!r}."
        )
    return resolved.render_as_string(hide_password=False), expected


def _snapshot(url: str, expected: str) -> tuple[str, str]:
    parsed = make_url(url)
    if parsed.database != expected:
        raise SystemExit(
            f"Refusing migration: connected database {parsed.database!r} "
            f"is not {expected!r}."
        )
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            database = connection.execute(text("select current_database()")).scalar_one()
            revision = connection.execute(
                text("select version_num from public.alembic_version")
            ).scalar_one()
    finally:
        engine.dispose()
    if database != expected:
        raise SystemExit(
            f"Refusing migration: current_database() is {database!r}, "
            f"expected {expected!r}."
        )
    return database, revision


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=("test", "e2e"), required=True)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    url, expected = _target_url(args.role)
    database, before = _snapshot(url, expected)
    print(f"[{args.role}] current_database={database} revision_before={before}")

    environment = os.environ.copy()
    environment["DATABASE_URL"] = url
    environment["ENV"] = "test" if args.role == "test" else "e2e"
    # Explicit permission for Alembic's global guard.
    environment["ALLOW_TEST_MIGRATIONS"] = "1"
    environment["MIGRATION_DB_NAME"] = expected
    environment.setdefault("MIGRATION_LOCK_TIMEOUT", "5s")
    environment.setdefault("MIGRATION_STATEMENT_TIMEOUT", "300s")
    environment.setdefault("MIGRATION_IDLE_TIMEOUT", "60s")
    environment.setdefault("LLM_PROVIDER", "fake")
    environment.setdefault("JWT_SECRET", "stage1-migration-only-secret-32-bytes")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=environment,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"Alembic upgrade failed with exit code {result.returncode}")

    database_after, after = _snapshot(url, expected)
    head = head_revision()
    if after != head:
        raise SystemExit(f"Expected revision {head}, got {after!r}")
    print(
        f"[{args.role}] current_database={database_after} revision_after={after}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
