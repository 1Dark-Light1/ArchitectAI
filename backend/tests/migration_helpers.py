"""Shared helpers for migration tests (and the guarded migration runner).

Kept free of pytest and of application settings at import time.
"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config


def head_revision() -> str:
    """The newest Alembic revision: later revisions must not break migration tests."""
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def known_revisions() -> set[str]:
    script = ScriptDirectory.from_config(alembic_config())
    return {item.revision for item in script.walk_revisions()}


def assert_test_database_at(revision: str) -> None:
    from sqlalchemy import text

    from backend.app.db.session import get_engine

    with get_engine().connect() as connection:
        database = connection.execute(text("select current_database()")).scalar_one()
        current = connection.execute(
            text("select version_num from public.alembic_version")
        ).scalar_one()
    assert database == "architectai_test"
    assert current == revision
