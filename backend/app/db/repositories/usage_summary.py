"""Aggregate token usage rows into API-facing summaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from ..models import LlmUsageRecord


@dataclass(frozen=True)
class UsageRow:
    record: LlmUsageRecord
    provider: str | None = None
    model: str | None = None


def _sum_optional(values: Iterable[int | None]) -> int | None:
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def summarize_usage(rows: Iterable[UsageRow]) -> dict:
    rows = list(rows)
    requests = len(rows)

    input_tokens = _sum_optional(row.record.input_tokens for row in rows)
    output_tokens = _sum_optional(row.record.output_tokens for row in rows)
    cached_tokens = _sum_optional(
        row.record.cached_input_tokens for row in rows
    )
    estimated_input = _sum_optional(
        row.record.estimated_input_tokens for row in rows
    )

    reported = sum(
        1
        for row in rows
        if row.record.input_tokens is not None
        or row.record.output_tokens is not None
    )
    if requests == 0 or reported == 0:
        token_status = "unknown"
    elif reported == requests:
        token_status = "reported"
    else:
        token_status = "partial"

    known_costs = [
        float(row.record.estimated_cost)
        for row in rows
        if row.record.estimated_cost is not None
    ]
    missing_costs = requests - len(known_costs)
    if requests == 0 or not known_costs:
        cost_status = "unknown"
        estimated_cost = None
    else:
        cost_status = "estimated" if missing_costs == 0 else "partial"
        estimated_cost = round(sum(known_costs), 10)

    fake_requests = sum(
        1 for row in rows if (row.provider or "").lower() == "fake"
    )
    models = sorted(
        {row.model for row in rows if row.model}, key=str.casefold
    )

    return {
        "requests": requests,
        "fake_requests": fake_requests,
        "models": models,
        "token": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cached_input_tokens": cached_tokens,
            "estimated_input_tokens": estimated_input,
            "status": token_status,
        },
        "cost": {
            "currency": "USD",
            "estimated_cost_usd": estimated_cost,
            "estimated_cost_status": cost_status,
            "actual_cost_usd": None,
            "actual_cost_status": "unknown",
            "requests_without_cost": missing_costs,
        },
    }
