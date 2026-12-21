"""Start the API against the dedicated E2E database.

Usage (from the repository root):

    python backend/scripts/run_e2e_api.py

The script refuses to start unless ``E2E_DATABASE_URL`` points at the dedicated
``architectai_e2e`` database and differs from both the working and pytest
databases.  It creates that database if needed, applies migrations, and then
starts uvicorn with ``DATABASE_URL`` switched to the E2E database.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.tests.database_guard import (  # noqa: E402
    UnsafeDatabaseConfig,
    assert_safe_database_url,
    resolve_safe_database_url,
)


def main() -> None:
    load_dotenv(ROOT / ".env")

    source_env = (os.environ.get("ENV") or "").strip().lower()
    if source_env in {"production", "prod"}:
        raise SystemExit(
            "Refusing to start E2E with ENV=production. "
            "The E2E database must never be a production database."
        )

    working_url = os.environ.get("DATABASE_URL")
    test_url = os.environ.get("TEST_DATABASE_URL")
    e2e_url_raw = os.environ.get("E2E_DATABASE_URL")

    try:
        e2e_url = resolve_safe_database_url(
            role="e2e",
            database_url=e2e_url_raw,
            working_url=working_url,
            environment="test",
            other_urls=(test_url,),
        )
    except UnsafeDatabaseConfig as exc:
        raise SystemExit(f"Unsafe E2E database configuration: {exc}") from exc

    e2e_name = e2e_url.database
    if e2e_name is None:
        raise SystemExit("E2E_DATABASE_URL must include a database name.")

    _ensure_database(e2e_url)

    os.environ["DATABASE_URL"] = e2e_url.render_as_string(hide_password=False)
    os.environ["ENV"] = "test"
    os.environ["LLM_PROVIDER"] = "fake"
    os.environ["ALLOW_TEST_MIGRATIONS"] = "1"
    os.environ["MIGRATION_DB_NAME"] = e2e_name
    os.environ.setdefault("JWT_SECRET", "e2e-cookie-secret-at-least-32-bytes-long")

    assert_safe_database_url(
        role="e2e",
        database_url=os.environ["DATABASE_URL"],
        working_url=working_url,
        environment="test",
        other_urls=(test_url,),
    )

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")

    import uvicorn  # noqa: PLC0415 - import after the safe URL is installed

    port = int(os.environ.get("E2E_API_PORT", "8000"))
    print(f"E2E API using database {e2e_name!r} on http://127.0.0.1:{port}")
    uvicorn.run(
        "backend.app.main:app",
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )


def _ensure_database(e2e_url: URL) -> None:
    """Create the dedicated E2E database when it does not exist yet."""

    admin_url = e2e_url.set(database="postgres")
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            exists = connection.execute(
                text("select 1 from pg_database where datname = :name"),
                {"name": e2e_url.database},
            ).scalar()
            if exists:
                return
            # The name is validated against the fixed allow-list by the guard.
            connection.execute(
                text(f'CREATE DATABASE "{e2e_url.database}"')
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
