"""LLM provider factory (configuration-driven, no paid calls in tests)."""

from __future__ import annotations

import logging

from backend.workflow_engine import LLMProvider

from ..config import get_settings
from .fake_provider import FakeProvider

logger = logging.getLogger(__name__)


def get_provider() -> LLMProvider:
    settings = get_settings()
    if settings.llm_provider.strip().lower() == "fake":
        return FakeProvider()

    from openai import OpenAI

    from backend.project_workflow_v2 import OpenAICompatibleProvider

    if not settings.openai_api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is required when LLM_PROVIDER is not 'fake'."
        )
    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
    )
    return OpenAICompatibleProvider(client, settings.llm_model)
