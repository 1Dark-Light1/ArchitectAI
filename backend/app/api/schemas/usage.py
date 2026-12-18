"""Usage and cost schemas shared by substage details and statistics.

The backend only stores token usage reported by the provider and an estimated
cost derived from the local pricing table. Billed (actual) cost is never
available, so it is always reported as unknown instead of being invented.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TokenSummary(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    estimated_input_tokens: int | None = None
    status: Literal["reported", "partial", "unknown"] = "unknown"


class CostSummary(BaseModel):
    currency: str = "USD"
    estimated_cost_usd: float | None = None
    estimated_cost_status: Literal["estimated", "partial", "unknown"] = "unknown"
    actual_cost_usd: float | None = None
    actual_cost_status: Literal["unknown"] = "unknown"
    requests_without_cost: int = 0


class UsageSummary(BaseModel):
    requests: int = 0
    fake_requests: int = 0
    models: list[str] = Field(default_factory=list)
    token: TokenSummary = Field(default_factory=TokenSummary)
    cost: CostSummary = Field(default_factory=CostSummary)
