"""Import the Knowledge Base seed catalog into a test or E2E database.

The target is chosen with ``--role`` and resolved from ``TEST_DATABASE_URL`` /
``E2E_DATABASE_URL`` by the same safety checks as the migration runner.  The
working database is never reachable from here: the URL is validated (database
name, local host) before any connection is opened, and the physical database
name is verified after connecting.

    python -m backend.scripts.import_knowledge_catalog --role e2e

``--role primary`` targets ``DATABASE_URL`` (``architectai_bd``) and needs the
same explicit opt-in as a primary migration (``ALLOW_PRIMARY_MIGRATION=1``,
``MIGRATION_DB_NAME=architectai_bd``, ``PRIMARY_BACKUP_PATH``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.migration_guard import (  # noqa: E402
    ALLOWED_MIGRATION_DATABASES,
    LOCAL_HOSTS,
    PRIMARY_DATABASE,
    UnsafeMigrationTarget,
    assert_primary_permission,
)
from backend.app.services.knowledge_import import (  # noqa: E402
    DEFAULT_CATALOG_PATH,
    import_catalog,
    load_catalog,
)


class UnsafeSeedTarget(RuntimeError):
    """Raised when the seed target is not a local test/E2E database."""


def assert_seed_target(url: URL) -> None:
    database = (url.database or "").strip()
    host = (url.host or "").strip().lower()
    if host not in LOCAL_HOSTS:
        raise UnsafeSeedTarget(f"Refusing to seed a non-local host: {host!r}.")
    if database == PRIMARY_DATABASE:
        try:
            assert_primary_permission()
        except UnsafeMigrationTarget as error:
            raise UnsafeSeedTarget(str(error)) from error
    elif database not in ALLOWED_MIGRATION_DATABASES:
        raise UnsafeSeedTarget(
            f"Refusing to seed {database!r}: only "
            f"{sorted(ALLOWED_MIGRATION_DATABASES)} are allowed."
        )


def run_import(url: URL, catalog_path: Path = DEFAULT_CATALOG_PATH) -> dict:
    """Validate the target, then import the catalog in one transaction."""
    assert_seed_target(url)
    catalog = load_catalog(catalog_path)
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            actual = connection.execute(text("select current_database()")).scalar_one()
        if actual != url.database:
            raise UnsafeSeedTarget(
                f"Connected to {actual!r}, but the URL targets {url.database!r}."
            )
        with Session(engine) as session:
            summary = import_catalog(session, catalog)
            session.commit()
    finally:
        engine.dispose()
    return {
        "database": url.database,
        "catalog_version": catalog.catalog_version,
        **summary.as_dict(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=("test", "e2e", "primary"), required=True)
    parser.add_argument("--file", type=Path, default=DEFAULT_CATALOG_PATH)
    args = parser.parse_args(argv)

    load_dotenv(ROOT / ".env")
    from backend.scripts.migrate_stage1 import _target_url

    try:
        if args.role == "primary":
            url_text = os.environ.get("DATABASE_URL", "")
            if (make_url(url_text).database if url_text else None) != PRIMARY_DATABASE:
                raise UnsafeSeedTarget(
                    f"--role primary needs DATABASE_URL to name {PRIMARY_DATABASE!r}."
                )
        else:
            url_text, _expected = _target_url(args.role)
        result = run_import(make_url(url_text), args.file)
    except UnsafeSeedTarget as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    for message in result["relation_conflicts"]:
        print(f"WARNING: {message}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
