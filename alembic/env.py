"""Alembic environment: URL from application settings, metadata from ORM models."""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool, text

# Make the project root importable when alembic runs as a console script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.config import get_settings  # noqa: E402
from backend.app.db import models  # noqa: E402,F401  (registers all tables)
from backend.app.db.base import Base  # noqa: E402
from backend.app.db.migration_guard import (  # noqa: E402
    assert_connected_database,
    assert_migration_target_allowed,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    return get_settings().database_url


def run_migrations_offline() -> None:
    url = _database_url()
    assert_migration_target_allowed(url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        include_schemas=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _database_url()
    parsed = assert_migration_target_allowed(url)
    section = config.get_section(config.config_ini_section) or {}
    section["sqlalchemy.url"] = url
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        actual_database = connection.execute(
            text("select current_database()")
        ).scalar_one()
        # This must stay before context.run_migrations and any DDL.
        assert_connected_database(parsed, actual_database)
        # The guard SELECT autobegins a transaction. End it before Alembic
        # opens its own migration transaction, otherwise Alembic's DDL and
        # version stamp can be rolled back with the outer connection context.
        connection.rollback()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_schemas=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
