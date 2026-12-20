"""LLM model / configuration catalog persistence."""

from __future__ import annotations

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from backend.workflow_capabilities import KNOWN_MODEL_LIMITS
from backend.workflow_pricing import MODEL_PRICING

from ..models import LlmConfiguration, LlmModel

DEFAULT_CONTEXT_TOKENS = 1_000_000
DEFAULT_OUTPUT_TOKENS = 128_000


def get_or_create_model(
    session: Session,
    *,
    provider: str,
    identifier: str,
    display_name: str | None = None,
    context_window_tokens: int | None = None,
    max_output_tokens: int | None = None,
) -> LlmModel:
    model = session.scalar(
        select(LlmModel).where(
            LlmModel.provider == provider,
            LlmModel.model_identifier == identifier,
        )
    )
    if model is not None:
        return model

    known = KNOWN_MODEL_LIMITS.get(identifier, {})
    pricing = MODEL_PRICING.get(identifier.casefold())
    model = LlmModel(
        provider=provider,
        model_identifier=identifier,
        display_name=display_name or identifier,
        context_window_tokens=(
            context_window_tokens
            or known.get("model_context_limit")
            or DEFAULT_CONTEXT_TOKENS
        ),
        max_output_tokens=(
            max_output_tokens
            or known.get("provider_output_limit")
            or DEFAULT_OUTPUT_TOKENS
        ),
        input_price_per_million=(
            pricing.input_per_million if pricing is not None else None
        ),
        output_price_per_million=(
            pricing.output_per_million if pricing is not None else None
        ),
        currency="USD",
    )
    session.add(model)
    session.flush()
    return model


def get_or_create_default_configuration(
    session: Session, model: LlmModel
) -> LlmConfiguration:
    # Reuse any active configuration of this model (the default one first).
    existing = session.scalar(
        select(LlmConfiguration)
        .where(
            LlmConfiguration.model_id == model.id,
            LlmConfiguration.is_active.is_(True),
        )
        .order_by(LlmConfiguration.is_default.desc(), LlmConfiguration.created_at)
        .limit(1)
    )
    if existing is not None:
        return existing

    # uq_llm_configurations_default allows one active default for the whole
    # catalog, so a model added later only becomes the default if none exists.
    default_exists = session.scalar(
        select(
            exists().where(
                LlmConfiguration.is_default.is_(True),
                LlmConfiguration.is_active.is_(True),
            )
        )
    )
    configuration = LlmConfiguration(
        model_id=model.id,
        name=f"default-{model.model_identifier}"[:150],
        is_default=not default_exists,
        is_active=True,
    )
    session.add(configuration)
    session.flush()
    return configuration
