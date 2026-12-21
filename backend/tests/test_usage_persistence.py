"""Usage rows must fit their columns for real model names.

Regression: the token counter reports ``"<method>:<model>"`` (for example
``tiktoken-o200k_base-approximation:gpt-6-luna``, 44 characters) and the column
``llm_usage_records.token_count_method`` holds 30.  The fake provider never hit
this, so the first real request completed but its usage row failed to persist.
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from backend.app.db.models import LlmUsageRecord
from backend.app.db.repositories.usage import (
    TOKEN_COUNT_METHOD_MAX_LENGTH,
    persisted_token_count_method,
)
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.run_service import start_run


class RealisticModelNameProvider(FakeProvider):
    """Fake responses, but a real-looking model id so the tiktoken counter is chosen."""

    model = "gpt-6-luna"


@pytest.mark.parametrize(
    "reported,expected",
    [
        ("tiktoken-o200k_base-approximation:gpt-6-luna", "tiktoken-o200k-approx"),
        ("tiktoken-exact-model-chat-estimate:gpt-4o", "tiktoken-exact-chat"),
        ("tiktoken-o200k_base-approximation", "tiktoken-o200k-approx"),
        ("test-estimate", "test-estimate"),
        ("utf8-bytes:fake-model", "utf8-bytes"),
    ],
)
def test_token_count_method_is_stored_without_the_model_suffix(
    reported: str, expected: str
) -> None:
    assert persisted_token_count_method(reported) == expected


@pytest.mark.parametrize(
    "reported",
    ["x" * 80, "a-very-long-future-counting-method-name:some-model", ":only-a-suffix"],
)
def test_token_count_method_never_exceeds_the_column(reported: str) -> None:
    stored = persisted_token_count_method(reported)
    assert stored is None or len(stored) <= TOKEN_COUNT_METHOD_MAX_LENGTH


def test_missing_method_stays_missing() -> None:
    assert persisted_token_count_method(None) is None


def test_full_run_with_a_realistic_model_name_persists_every_usage_row() -> None:
    outcome = start_run(
        description="An online store with a catalog, a shopping cart and checkout.",
        provider=RealisticModelNameProvider(),
        project_name="Realistic model name",
    )
    assert outcome.status == "COMPLETED"
    with session_scope() as session:
        rows = list(
            session.scalars(
                select(LlmUsageRecord).where(LlmUsageRecord.workflow_run_id == outcome.run_id)
            )
        )
        assert len(rows) >= 21  # at least one request per substage
        assert all(
            row.token_count_method is None
            or len(row.token_count_method) <= TOKEN_COUNT_METHOD_MAX_LENGTH
            for row in rows
        )
        assert session.scalar(select(func.count()).select_from(LlmUsageRecord)) == len(rows)
