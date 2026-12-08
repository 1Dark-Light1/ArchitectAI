import argparse
import json
import logging
import os
import sys
import time
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

from .workflow_context import (
    DEFAULT_CONTEXT_WINDOW_TOKENS,
    DEFAULT_CONTEXT_SAFETY_MARGIN_TOKENS,
    DEFAULT_MAX_CONTEXT_REDUCTION_ATTEMPTS,
    DEFAULT_CAPABILITY_CACHE_TTL_SECONDS,
    TokenBudgetConfig,
    validate_substage_budgets,
)
from .workflow_definitions import STAGES
from .workflow_engine import ProviderCompletion, WorkflowExecutionError, run_workflow
from .workflow_capabilities import (
    ModelCapabilities,
    discover_model_capabilities,
)

load_dotenv()


DEFAULT_MODEL = "gpt-6-luna"
DEFAULT_BASE_URL = "https://api.openai.com/v1"

class OpenAICompatibleProvider:
    """Adapter between the workflow's provider-neutral interface and OpenAI SDK."""

    def __init__(self, client: OpenAI, model: str):
        self.client = client
        self.model = model
        self._capabilities: ModelCapabilities | None = None

    def discover_capabilities(
        self,
        *,
        timeout_seconds: float = 2.0,
        cache_ttl_seconds: float = 300.0,
    ) -> ModelCapabilities:
        if self._capabilities is None:
            self._capabilities = discover_model_capabilities(
                self.client,
                self.model,
                timeout_seconds=timeout_seconds,
                cache_ttl_seconds=cache_ttl_seconds,
            )
        return self._capabilities

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
    ) -> str:
        completion = self._request(
            system_prompt,
            user_prompt,
            max_tokens=max_tokens,
            stage_id="unspecified",
            substage="unspecified",
            attempt_number=1,
            estimated_input_tokens=None,
            token_count_method=None,
        )
        if completion.response_status != "completed":
            details = (
                f" (reason: {completion.incomplete_reason})"
                if completion.incomplete_reason
                else ""
            )
            raise RuntimeError(
                f"Model response status was {completion.response_status!r}{details}."
            )
        if not completion.content or not completion.content.strip():
            raise RuntimeError("The model returned an empty response.")
        return completion.content

    def complete_with_usage(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        stage_id: str,
        substage: str,
        attempt_number: int,
        estimated_input_tokens: int,
        token_count_method: str,
    ) -> ProviderCompletion:
        return self._request(
            system_prompt,
            user_prompt,
            max_tokens=max_tokens,
            stage_id=stage_id,
            substage=substage,
            attempt_number=attempt_number,
            estimated_input_tokens=estimated_input_tokens,
            token_count_method=token_count_method,
        )

    def _request(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        stage_id: str,
        substage: str,
        attempt_number: int,
        estimated_input_tokens: int | None,
        token_count_method: str | None,
    ) -> ProviderCompletion:
        started = time.perf_counter()
        provider_output_limit = (
            self._capabilities.provider_output_limit
            if self._capabilities is not None
            else None
        )
        effective_max_output = (
            min(max_tokens, provider_output_limit)
            if provider_output_limit is not None
            else max_tokens
        )
        response = self.client.responses.create(
            model=self.model,
            instructions=system_prompt,
            input=user_prompt,
            max_output_tokens=effective_max_output,
        )
        response_status = getattr(response, "status", "completed")
        incomplete_details = getattr(response, "incomplete_details", None)
        incomplete_reason = _detail_value(incomplete_details, "reason")
        content = getattr(response, "output_text", None) or ""
        usage = getattr(response, "usage", None)
        input_tokens = _usage_count(usage, "input_tokens", "prompt_tokens")
        output_tokens = _usage_count(usage, "output_tokens", "completion_tokens")
        total_tokens = _usage_count(usage, "total_tokens")
        cached_input_tokens = _cached_input_tokens(usage)
        duration = time.perf_counter() - started
        model_identifier = getattr(response, "model", None) or self.model
        logging.getLogger(__name__).info(
            "LLM response usage stage=%s substage=%s attempt=%d model=%s "
            "estimated_input_tokens=%s actual_input_tokens=%s "
            "actual_output_tokens=%s actual_total_tokens=%s "
            "actual_cached_input_tokens=%s "
            "response_status=%s incomplete_reason=%s "
            "token_count_method=%s duration_seconds=%.4f usage_available=%s",
            stage_id,
            substage,
            attempt_number,
            model_identifier,
            estimated_input_tokens,
            input_tokens,
            output_tokens,
            total_tokens,
            cached_input_tokens,
            response_status,
            incomplete_reason,
            token_count_method,
            duration,
            input_tokens is not None
            or output_tokens is not None
            or total_tokens is not None,
        )

        return ProviderCompletion(
            content=content or "",
            model_identifier=model_identifier,
            actual_input_tokens=input_tokens,
            actual_output_tokens=output_tokens,
            actual_total_tokens=total_tokens,
            request_duration_seconds=duration,
            response_status=str(response_status),
            incomplete_reason=(
                str(incomplete_reason) if incomplete_reason is not None else None
            ),
            actual_cached_input_tokens=cached_input_tokens,
        )


def _detail_value(details: Any, field_name: str) -> Any:
    if isinstance(details, dict):
        return details.get(field_name)
    return getattr(details, field_name, None) if details is not None else None


def _usage_count(usage: Any, *field_names: str) -> int | None:
    if usage is None:
        return None
    for field_name in field_names:
        value = (
            usage.get(field_name)
            if isinstance(usage, dict)
            else getattr(usage, field_name, None)
        )
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def _cached_input_tokens(usage: Any) -> int | None:
    if usage is None:
        return None
    details = (
        usage.get("input_tokens_details")
        if isinstance(usage, dict)
        else getattr(usage, "input_tokens_details", None)
    )
    if details is None:
        return None
    return _usage_count(details, "cached_tokens")
    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=(
            "Run the modular seven-stage ArchitectAI workflow "
            "(three sequential substages per stage)."
        )
    )
    parser.add_argument(
        "description",
        nargs="*",
        help="Project description. If omitted, you will be prompted to enter it.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("LLM_MODEL", DEFAULT_MODEL),
        help="OpenAI-compatible model name (default: %(default)s)",
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("OPENAI_BASE_URL", DEFAULT_BASE_URL),
        help="OpenAI-compatible API URL (default: %(default)s)",
    )
    parser.add_argument(
        "--context-window-tokens",
        type=int,
        default=os.getenv("LLM_CONTEXT_WINDOW_TOKENS"),
        help=(
            "Model context window in tokens; configure it for the selected model. "
        ),
    )
    parser.add_argument(
        "--context-safety-margin-tokens",
        type=int,
        default=os.getenv(
            "LLM_CONTEXT_SAFETY_MARGIN_TOKENS",
            str(DEFAULT_CONTEXT_SAFETY_MARGIN_TOKENS),
        ),
        help=(
            "Tokens reserved as a safety margin below the context limit "
            "(default: %(default)s; override with "
            "LLM_CONTEXT_SAFETY_MARGIN_TOKENS)"
        ),
    )
    parser.add_argument(
        "--model-context-window-tokens",
        type=int,
        default=os.getenv("LLM_MODEL_CONTEXT_WINDOW_TOKENS"),
        help="Explicit model context window limit.",
    )
    parser.add_argument(
        "--server-context-window-tokens",
        type=int,
        default=os.getenv("LLM_SERVER_CONTEXT_WINDOW_TOKENS"),
        help="Explicit inference-server context window limit.",
    )
    parser.add_argument(
        "--provider-input-limit-tokens",
        type=int,
        default=os.getenv("LLM_PROVIDER_INPUT_LIMIT_TOKENS"),
        help="Explicit provider maximum input token limit.",
    )
    parser.add_argument(
        "--provider-output-limit-tokens",
        type=int,
        default=os.getenv("LLM_PROVIDER_OUTPUT_LIMIT_TOKENS"),
        help="Explicit provider maximum output token limit.",
    )
    parser.add_argument(
        "--max-context-reduction-attempts",
        type=int,
        default=os.getenv(
            "LLM_MAX_CONTEXT_REDUCTION_ATTEMPTS",
            str(DEFAULT_MAX_CONTEXT_REDUCTION_ATTEMPTS),
        ),
        help="Maximum declared context reductions per substage.",
    )
    parser.add_argument(
        "--capability-discovery-timeout-seconds",
        type=float,
        default=os.getenv(
            "LLM_CAPABILITY_DISCOVERY_TIMEOUT_SECONDS",
            "2",
        ),
        help="Timeout for provider capability discovery.",
    )
    parser.add_argument(
        "--capability-cache-ttl-seconds",
        type=float,
        default=os.getenv(
            "LLM_CAPABILITY_CACHE_TTL_SECONDS",
            str(DEFAULT_CAPABILITY_CACHE_TTL_SECONDS),
        ),
        help="Capability cache lifetime in seconds.",
    )

    args = parser.parse_args()
    if not args.model:
        parser.error("Set LLM_MODEL in .env or provide --model.")

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        parser.error("OPENAI_API_KEY is missing. Check your .env file.")


    project_description = " ".join(args.description).strip()
    if not project_description:
        try:
            project_description = input("Describe your project: ").strip()
        except EOFError:
            project_description = ""
    if not project_description:
        parser.error("A non-empty project description is required.")

    context_window_tokens = (
        args.context_window_tokens
        if args.context_window_tokens is not None
        else None
    )

    try:
        token_budget = TokenBudgetConfig(
            context_window_tokens=(
                context_window_tokens
                if context_window_tokens is not None
                else DEFAULT_CONTEXT_WINDOW_TOKENS
            ),
            safety_margin_tokens=args.context_safety_margin_tokens,
            model_context_limit=args.model_context_window_tokens,
            server_context_limit=args.server_context_window_tokens,
            provider_input_limit=args.provider_input_limit_tokens,
            provider_output_limit=args.provider_output_limit_tokens,
            max_context_reduction_attempts=(
                args.max_context_reduction_attempts
            ),
            capability_discovery_timeout_seconds=(
                args.capability_discovery_timeout_seconds
            ),
            capability_cache_ttl_seconds=(
                args.capability_cache_ttl_seconds
            ),
        )
        validate_substage_budgets(STAGES, token_budget)
    except ValueError as error:
        parser.error(str(error))

    try:
        client = OpenAI(
            api_key=api_key,
            base_url=args.base_url,
        )
        provider = OpenAICompatibleProvider(client, args.model)
    except Exception as error:
        print(
            "Could not initialize the LLM provider "
            f"({type(error).__name__}). Check the API URL and credential configuration.",
            file=sys.stderr,
        )
        return 1

    try:
        report = run_workflow(
            provider,
            project_description,
            token_budget=token_budget,
        )
    except (WorkflowExecutionError, OpenAIError, OSError, ValueError) as error:
        print(f"Workflow failed: {error}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            report.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
    )
    if report.status.value == "needs_review":
        print("Workflow paused: review findings before continuing.", file=sys.stderr)
        return 2
    if report.status.value == "failed":
        print("Workflow failed before completion.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
