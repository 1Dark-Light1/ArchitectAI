"""Published OpenAI API token pricing used for transparent cost estimates.

Rates are USD per 1M tokens for Standard processing. Cache-write fees are not
included because the current Responses usage adapter does not report cache-write
token counts.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPricing:
    input_per_million: float
    cached_input_per_million: float
    output_per_million: float
    long_context_threshold: int | None = None
    long_input_per_million: float | None = None
    long_cached_input_per_million: float | None = None
    long_output_per_million: float | None = None


PRICING_VERSION = "openai-standard-2026-12"
MODEL_PRICING: dict[str, ModelPricing] = {
    "gpt-6-luna": ModelPricing(
        input_per_million=0.10,
        cached_input_per_million=0.01,
        output_per_million=0.50,
        long_context_threshold=272_000,
        long_input_per_million=0.20,
        long_cached_input_per_million=0.02,
        long_output_per_million=0.75,
    ),
}


def estimate_request_cost_usd(
    model_identifier: str | None,
    *,
    input_tokens: int | None,
    output_tokens: int | None,
    cached_input_tokens: int | None = None,
) -> float | None:
    """Estimate Standard API cost from reported usage; return None if unknown."""
    if model_identifier is None or input_tokens is None or output_tokens is None:
        return None
    pricing = MODEL_PRICING.get(model_identifier.casefold())
    if pricing is None:
        return None
    cached = min(max(cached_input_tokens or 0, 0), input_tokens)
    uncached = input_tokens - cached
    if (
        pricing.long_context_threshold is not None
        and input_tokens > pricing.long_context_threshold
    ):
        input_rate = pricing.long_input_per_million or pricing.input_per_million
        cached_rate = (
            pricing.long_cached_input_per_million
            or pricing.cached_input_per_million
        )
        output_rate = pricing.long_output_per_million or pricing.output_per_million
    else:
        input_rate = pricing.input_per_million
        cached_rate = pricing.cached_input_per_million
        output_rate = pricing.output_per_million
    cost = (
        uncached * input_rate
        + cached * cached_rate
        + output_tokens * output_rate
    ) / 1_000_000
    return round(cost, 12)
