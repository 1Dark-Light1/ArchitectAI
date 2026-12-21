"""Test configuration: isolated test database, migrated once per session."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy.engine import URL

from backend.tests.database_guard import (
    UnsafeDatabaseConfig,
    assert_safe_database_url,
    resolve_safe_database_url,
)

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

_WORKING_URL = os.environ.get("DATABASE_URL")
_TEST_URL_RAW = os.environ.get("TEST_DATABASE_URL")
_E2E_URL_RAW = os.environ.get("E2E_DATABASE_URL")
_SOURCE_ENV = (os.environ.get("ENV") or "").strip().lower()

if _SOURCE_ENV in {"production", "prod"}:
    raise RuntimeError(
        "Refusing to run backend tests with ENV=production. "
        "Tests are destructive and must only target a test database."
    )


def _assert_safe(url: str | URL | None) -> None:
    assert_safe_database_url(
        role="test",
        database_url=url,
        working_url=_WORKING_URL,
        environment="test",
        other_urls=(_E2E_URL_RAW,),
    )


try:
    TEST_URL = resolve_safe_database_url(
        role="test",
        database_url=_TEST_URL_RAW,
        working_url=_WORKING_URL,
        environment="test",
        other_urls=(_E2E_URL_RAW,),
    )
except UnsafeDatabaseConfig as exc:
    raise RuntimeError(f"Unsafe test database configuration: {exc}") from exc

os.environ["DATABASE_URL"] = TEST_URL.render_as_string(hide_password=False)
os.environ.setdefault("APPROVAL_MODE", "AUTOMATIC")
os.environ.setdefault("LLM_PROVIDER", "fake")
os.environ.setdefault("JWT_SECRET", "test-secret-do-not-use-in-production")
os.environ["ENV"] = "test"
# Alembic's global guard requires an explicit test/E2E permission and target.
os.environ["ALLOW_TEST_MIGRATIONS"] = "1"
os.environ["MIGRATION_DB_NAME"] = "architectai_test"


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    from alembic import command
    from alembic.config import Config

    from backend.app.config import get_settings
    from backend.app.db.base import Base  # noqa: F401
    from backend.app.db.session import reset_engine

    get_settings.cache_clear()
    reset_engine()

    _assert_safe(get_settings().database_url)

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")

    reset_engine()
    yield
    reset_engine()


@pytest.fixture(autouse=True)
def clean_database(migrated_database: None):
    from sqlalchemy import text

    import backend.app.db.models  # noqa: F401
    from backend.app.db.base import Base
    from backend.app.db.session import get_engine

    engine = get_engine()
    _assert_safe(engine.url)
    with engine.connect() as connection:
        database = connection.execute(
            text("select current_database()")
        ).scalar_one()
    assert database == "architectai_test", f"Unexpected database: {database!r}"
    table_names = ", ".join(
        f"{table.schema}.{table.name}" for table in Base.metadata.tables.values()
    )
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture(autouse=True)
def reset_login_throttle():
    from backend.app.core import login_throttle

    login_throttle.reset()


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from backend.app.main import create_app

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
        manager = getattr(app.state, "execution_manager", None)
        if manager is not None:
            manager.wait_all(timeout=120)
