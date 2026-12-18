"""Fail-fast safety checks for test and E2E database configuration.

The functions in this module are deliberately independent of FastAPI settings:
they can be unit-tested without opening a database connection.  They are used
before Alembic migrations and before any ``TRUNCATE`` in the test suite.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from sqlalchemy.engine import URL, make_url

Role = Literal["test", "e2e"]

ALLOWED_DATABASES: dict[Role, str] = {
    "test": "architectai_test",
    "e2e": "architectai_e2e",
}
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
ALLOWED_ENVIRONMENTS = frozenset({"test", "e2e"})


class UnsafeDatabaseConfig(RuntimeError):
    """Raised when a test/E2E database configuration is ambiguous or unsafe."""


def _as_url(value: str | URL | None, variable: str) -> URL:
    if isinstance(value, URL):
        return value
    if value is None or not value.strip():
        raise UnsafeDatabaseConfig(f"{variable} is required.")
    try:
        return make_url(value.strip())
    except Exception as exc:  # noqa: BLE001 - convert all parsing failures
        raise UnsafeDatabaseConfig(
            f"{variable} is not a valid SQLAlchemy database URL."
        ) from exc


def _database_name(url: URL) -> str:
    return (url.database or "").strip()


def _host(url: URL) -> str:
    return (url.host or "").strip().lower()


def resolve_safe_database_url(
    *,
    role: Role,
    database_url: str | URL | None,
    working_url: str | URL | None,
    environment: str | None,
    other_urls: Iterable[str | URL | None] = (),
) -> URL:
    """Validate ``database_url`` for a test/E2E role and return the parsed URL.

    The checks intentionally reject the configuration before any migration or
    destructive SQL can run.  A working database name must never be reusable as
    a test/E2E database, even if it lives on another host: such ambiguity is
    treated as unsafe.
    """

    if role not in ALLOWED_DATABASES:
        raise UnsafeDatabaseConfig(f"Unsupported database role: {role!r}.")

    env = (environment or "").strip().lower()
    if env not in ALLOWED_ENVIRONMENTS:
        raise UnsafeDatabaseConfig(
            f"Refusing to use a {role} database outside a test environment "
            f"(ENV={environment!r})."
        )

    expected = ALLOWED_DATABASES[role]
    work = _as_url(working_url, "DATABASE_URL")
    work_name = _database_name(work)
    if not work_name:
        raise UnsafeDatabaseConfig("DATABASE_URL must include a database name.")
    if work_name in ALLOWED_DATABASES.values():
        raise UnsafeDatabaseConfig(
            "DATABASE_URL points at a reserved test/E2E database "
            f"({work_name!r}); refusing to continue."
        )

    target = _as_url(
        database_url,
        "TEST_DATABASE_URL" if role == "test" else "E2E_DATABASE_URL",
    )
    target_name = _database_name(target)
    if target_name != expected:
        raise UnsafeDatabaseConfig(
            f"{role.upper()}_DATABASE_URL must point at {expected!r}; "
            f"got {target_name!r}."
        )
    if _host(target) not in LOCAL_HOSTS:
        raise UnsafeDatabaseConfig(
            f"{role.upper()}_DATABASE_URL must use a local host; "
            f"got {target.host!r}."
        )
    if target_name == work_name:
        raise UnsafeDatabaseConfig(
            f"{role.upper()}_DATABASE_URL must not be the working database "
            f"({work_name!r})."
        )

    for index, other in enumerate(other_urls):
        if other is None or other == "":
            continue
        other_url = _as_url(other, f"other_urls[{index}]")
        if _database_name(other_url) == target_name:
            raise UnsafeDatabaseConfig(
                f"{role.upper()}_DATABASE_URL must be distinct from the other "
                f"test database ({target_name!r})."
            )

    return target


def assert_safe_database_url(
    *,
    role: Role,
    database_url: str | URL | None,
    working_url: str | URL | None,
    environment: str | None,
    other_urls: Iterable[str | URL | None] = (),
) -> URL:
    """Defence-in-depth wrapper used immediately before migrations/SQL."""

    return resolve_safe_database_url(
        role=role,
        database_url=database_url,
        working_url=working_url,
        environment=environment,
        other_urls=other_urls,
    )
