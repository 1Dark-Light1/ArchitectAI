"""Tests for the fail-fast test/E2E database guard."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from backend.tests.database_guard import (
    UnsafeDatabaseConfig,
    assert_safe_database_url,
    resolve_safe_database_url,
)

WORKING_URL = "postgresql+psycopg://user:pass@127.0.0.1:5432/architectai_bd"
TEST_URL = "postgresql+psycopg://user:pass@127.0.0.1:5432/architectai_test"
E2E_URL = "postgresql+psycopg://user:pass@127.0.0.1:5432/architectai_e2e"
ROOT = Path(__file__).resolve().parents[2]


def _resolve(**overrides):
    values = {
        "role": "test",
        "database_url": TEST_URL,
        "working_url": WORKING_URL,
        "environment": "test",
        "other_urls": (E2E_URL,),
    }
    values.update(overrides)
    return resolve_safe_database_url(**values)


def test_accepts_the_explicit_test_database() -> None:
    url = _resolve()

    assert url.database == "architectai_test"
    assert url.host == "127.0.0.1"


def test_accepts_the_explicit_e2e_database() -> None:
    url = _resolve(
        role="e2e",
        database_url=E2E_URL,
        other_urls=(TEST_URL,),
    )

    assert url.database == "architectai_e2e"


@pytest.mark.parametrize("missing", [None, "", "   "])
def test_rejects_a_missing_database_url(missing: str | None) -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="required"):
        _resolve(database_url=missing)


def test_rejects_an_invalid_database_url() -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="not a valid"):
        _resolve(database_url="not-a-url")


def test_rejects_a_different_database_name() -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="architectai_test"):
        _resolve(database_url=WORKING_URL)


def test_rejects_a_working_url_that_looks_like_a_test_database() -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="reserved test/E2E"):
        _resolve(working_url=TEST_URL)


def test_rejects_production_environment() -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="outside a test environment"):
        _resolve(environment="production")


def test_rejects_an_unknown_environment() -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="outside a test environment"):
        _resolve(environment="development")


def test_rejects_a_non_local_database_host() -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="local host"):
        _resolve(
            database_url="postgresql+psycopg://u:p@db.example.com:5432/architectai_test"
        )


def test_rejects_test_and_e2e_on_the_same_database() -> None:
    with pytest.raises(UnsafeDatabaseConfig, match="distinct"):
        _resolve(other_urls=(TEST_URL,))


def test_assert_wrapper_accepts_a_parsed_url() -> None:
    url = assert_safe_database_url(
        role="test",
        database_url=make_url(TEST_URL),
        working_url=make_url(WORKING_URL),
        environment="test",
        other_urls=(E2E_URL,),
    )

    assert url.database == "architectai_test"


def _nested_collect(overrides: dict[str, str]) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment.update(overrides)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "backend/tests/test_database_guard.py",
            "--collect-only",
            "-q",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


def test_fail_fast_refuses_to_truncate_the_working_database() -> None:
    result = _nested_collect(
        {
            "DATABASE_URL": WORKING_URL,
            "TEST_DATABASE_URL": WORKING_URL,
            "E2E_DATABASE_URL": E2E_URL,
            "ENV": "test",
        }
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Unsafe test database configuration" in output


def test_fail_fast_refuses_a_production_environment() -> None:
    result = _nested_collect(
        {
            "DATABASE_URL": WORKING_URL,
            "TEST_DATABASE_URL": TEST_URL,
            "E2E_DATABASE_URL": E2E_URL,
            "ENV": "production",
        }
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "ENV=production" in output


def test_e2e_runner_refuses_a_working_database_before_startup() -> None:
    environment = os.environ.copy()
    environment.update(
        {
            "DATABASE_URL": WORKING_URL,
            "TEST_DATABASE_URL": TEST_URL,
            "E2E_DATABASE_URL": WORKING_URL,
            "ENV": "test",
        }
    )
    result = subprocess.run(
        [sys.executable, "backend/scripts/run_e2e_api.py"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Unsafe E2E database configuration" in output
