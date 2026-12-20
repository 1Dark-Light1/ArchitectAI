"""LLM usage persistence (tokens, cost, retries)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.workflow_models import TokenUsageRecord, WorkflowTokenUsage

from ..mapping import request_status, stage_key, substage_key
from ..models import (
    LlmUsageRecord,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)


TOKEN_COUNT_METHOD_MAX_LENGTH = 30  # llm.llm_usage_records.token_count_method

_TOKEN_COUNT_METHOD_CODES = {
    "tiktoken-o200k_base-approximation": "tiktoken-o200k-approx",
    "tiktoken-exact-model-chat-estimate": "tiktoken-exact-chat",
}


def persisted_token_count_method(method: str | None) -> str | None:
    """Fit the counter's ``"<method>:<model>"`` label into the 30-character column.

    The model is already stored through ``model_id``, so only the counting
    method is kept; long labels use a short code, unknown ones are cut.
    """
    if method is None:
        return None
    label = method.split(":", 1)[0]
    return _TOKEN_COUNT_METHOD_CODES.get(label, label)[:TOKEN_COUNT_METHOD_MAX_LENGTH]


def create_usage_record(
    session: Session,
    *,
    run_id: uuid.UUID,
    substage: WorkflowSubstageExecution | None,
    record: TokenUsageRecord,
    model_id: uuid.UUID,
    configuration_id: uuid.UUID | None = None,
) -> LlmUsageRecord | None:
    """Insert one usage row, deduplicated by (substage row, attempt).

    Replayed attempts reuse the original answer and must not double-count cost.
    """
    if substage is not None:
        existing = session.scalar(
            select(LlmUsageRecord.id).where(
                LlmUsageRecord.substage_execution_id == substage.id,
                LlmUsageRecord.attempt_number == record.attempt_number,
            )
        )
        if existing is not None:
            return None

    duration_ms = (
        int(record.request_duration_seconds * 1000)
        if record.request_duration_seconds is not None
        else None
    )
    failed = record.request_status != "succeeded"
    row = LlmUsageRecord(
        workflow_run_id=run_id,
        substage_execution_id=substage.id if substage is not None else None,
        model_id=model_id,
        configuration_id=configuration_id,
        input_tokens=record.actual_input_tokens,
        output_tokens=record.actual_output_tokens,
        total_tokens=record.actual_total_tokens,
        estimated_cost=record.estimated_cost_usd,
        duration_ms=duration_ms,
        request_status=request_status(record.request_status),
        provider_request_id=None,
        error_code=record.response_status if failed else None,
        error_message=record.rejection_reason or record.incomplete_reason,
        attempt_number=record.attempt_number,
        request_sent=record.request_sent,
        estimated_input_tokens=record.estimated_input_tokens,
        cached_input_tokens=record.actual_cached_input_tokens,
        effective_input_limit=record.effective_input_limit,
        token_count_method=persisted_token_count_method(record.token_count_method),
    )
    session.add(row)
    session.flush()
    return row


def _substage_lookup(
    session: Session, run_id: uuid.UUID
) -> dict[tuple[str, str, int], uuid.UUID]:
    rows = session.execute(
        select(
            WorkflowStageExecution.stage_key,
            WorkflowSubstageExecution.substage_key,
            WorkflowSubstageExecution.attempt_number,
            WorkflowSubstageExecution.id,
        )
        .join(
            WorkflowSubstageExecution,
            WorkflowSubstageExecution.stage_execution_id == WorkflowStageExecution.id,
        )
        .where(WorkflowStageExecution.workflow_run_id == run_id)
    ).all()
    return {(stage, substage, attempt): sub_id for stage, substage, attempt, sub_id in rows}


def persist_usage(
    session: Session,
    *,
    run_id: uuid.UUID,
    usage: WorkflowTokenUsage,
    model_id: uuid.UUID,
    configuration_id: uuid.UUID | None = None,
) -> int:
    """Bulk persistence (kept for callers that only have the final report)."""
    lookup = _substage_lookup(session, run_id)
    written = 0
    for record in usage.requests:
        key = (
            stage_key(record.stage_id),
            substage_key(record.substage),
            record.attempt_number,
        )
        substage_id = lookup.get(key)
        if substage_id is None:
            continue
        if create_usage_record(
            session,
            run_id=run_id,
            substage=session.get(WorkflowSubstageExecution, substage_id),
            record=record,
            model_id=model_id,
            configuration_id=configuration_id,
        ) is not None:
            written += 1
    return written
