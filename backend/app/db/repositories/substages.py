"""Substage execution rows: one row per LLM attempt, including failures."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.workflow_engine import SubstageEvent

from ..mapping import substage_key
from ..models import (
    LlmModel,
    LlmUsageRecord,
    ValidationCheck,
    ValidationFinding,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from .usage import create_usage_record
from .usage_summary import UsageRow

_TERMINAL_EVENT_STATUS = {"succeeded", "failed", "incomplete"}


def get_or_create_substage(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    substage: str,
    attempt_number: int,
    revision: int | None = None,
    operation_id: uuid.UUID | None = None,
    execution_attempt: int = 1,
    isolate_operation: bool = False,
) -> WorkflowSubstageExecution:
    key = substage_key(substage)
    revision = revision or stage_execution.execution_revision
    query = select(WorkflowSubstageExecution).where(
        WorkflowSubstageExecution.stage_execution_id == stage_execution.id,
        WorkflowSubstageExecution.substage_key == key,
        WorkflowSubstageExecution.execution_revision == revision,
        WorkflowSubstageExecution.attempt_number == attempt_number,
    )
    if operation_id is not None and isolate_operation:
        query = query.where(
            WorkflowSubstageExecution.operation_id == operation_id,
            WorkflowSubstageExecution.execution_attempt == execution_attempt,
        )
    row = session.scalar(query)
    if row is None:
        row = WorkflowSubstageExecution(
            stage_execution_id=stage_execution.id,
            substage_key=key,
            execution_revision=revision,
            attempt_number=attempt_number,
            status="PENDING",
            operation_id=operation_id,
            execution_attempt=execution_attempt,
        )
        session.add(row)
        session.flush()
    else:
        if operation_id is not None:
            row.operation_id = operation_id
        row.execution_attempt = execution_attempt
    return row


def latest_substage(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    substage: str,
    revision: int | None = None,
) -> WorkflowSubstageExecution | None:
    revision = revision or stage_execution.execution_revision
    return session.scalar(
        select(WorkflowSubstageExecution)
        .where(
            WorkflowSubstageExecution.stage_execution_id == stage_execution.id,
            WorkflowSubstageExecution.substage_key == substage_key(substage),
            WorkflowSubstageExecution.execution_revision == revision,
        )
        .order_by(WorkflowSubstageExecution.attempt_number.desc())
        .limit(1)
    )


def apply_event(
    session: Session,
    *,
    run_id: uuid.UUID,
    stage_execution: WorkflowStageExecution,
    event: SubstageEvent,
    model_id: uuid.UUID,
    configuration_id: uuid.UUID | None = None,
    operation_id: uuid.UUID | None = None,
    execution_attempt: int = 1,
    revision: int | None = None,
    isolate_operation: bool = False,
) -> WorkflowSubstageExecution:
    """Persist one substage event; safe to call again on replay."""
    row = get_or_create_substage(
        session,
        stage_execution=stage_execution,
        substage=event.substage,
        attempt_number=event.attempt_number,
        revision=revision,
        operation_id=operation_id or event.operation_id,
        execution_attempt=execution_attempt,
        isolate_operation=isolate_operation,
    )
    if event.operation_id is not None:
        row.operation_id = event.operation_id
    if event.status == "started":
        row.status = "RUNNING"
        if row.started_at is None:
            row.started_at = event.occurred_at
    elif event.status == "provider_call_started":
        row.status = "RUNNING"
        row.provider_call_started_at = event.occurred_at
        if row.started_at is None:
            row.started_at = event.occurred_at
    elif event.status == "response_received":
        if row.status == "PENDING":
            row.status = "RUNNING"
        row.raw_response = event.response_text
        row.raw_response_received_at = event.occurred_at
    elif event.status == "succeeded":
        row.status = "COMPLETED"
        row.completed_at = event.occurred_at
        if event.response_text is not None:
            row.raw_response = event.response_text
            row.raw_response_received_at = (
                row.raw_response_received_at or event.occurred_at
            )
    else:
        row.status = "FAILED"
        row.completed_at = event.occurred_at
        row.error_code = event.status.upper()
        row.error_message = (event.error or "")[:4000] or None

    if event.usage_record is not None:
        create_usage_record(
            session,
            run_id=run_id,
            substage=row,
            record=event.usage_record,
            model_id=model_id,
            configuration_id=configuration_id,
        )
    session.flush()
    return row


def stored_raw_responses(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    revision: int | None = None,
    operation_id: uuid.UUID | None = None,
    execution_attempt: int | None = None,
) -> list[str]:
    """Raw model answers of the current revision, in deterministic call order."""
    revision = revision or stage_execution.execution_revision
    order = {"ANALYSIS": 0, "GENERATION": 1, "VALIDATION": 2}
    query = select(WorkflowSubstageExecution).where(
        WorkflowSubstageExecution.stage_execution_id == stage_execution.id,
        WorkflowSubstageExecution.execution_revision == revision,
        WorkflowSubstageExecution.raw_response.is_not(None),
    )
    if operation_id is not None:
        query = query.where(
            WorkflowSubstageExecution.operation_id == operation_id,
            WorkflowSubstageExecution.execution_attempt == execution_attempt,
        )
    rows = list(session.scalars(query))
    rows.sort(key=lambda row: (order.get(row.substage_key, 9), row.attempt_number))
    return [row.raw_response for row in rows if row.raw_response]


def trial_count(session: Session, stage_execution_id: uuid.UUID) -> int:
    return len(
        session.scalars(
            select(WorkflowSubstageExecution.id).where(
                WorkflowSubstageExecution.stage_execution_id == stage_execution_id
            )
        ).all()
    )


_SUBSTAGE_ORDER = {"ANALYSIS": 0, "GENERATION": 1, "VALIDATION": 2}


def list_attempts(
    session: Session, stage_execution_id: uuid.UUID
) -> list[WorkflowSubstageExecution]:
    """All stored attempts of every revision for one stage, in display order."""
    rows = list(
        session.scalars(
            select(WorkflowSubstageExecution).where(
                WorkflowSubstageExecution.stage_execution_id == stage_execution_id
            )
        )
    )
    rows.sort(
        key=lambda row: (
            _SUBSTAGE_ORDER.get(row.substage_key, 9),
            row.execution_revision,
            row.attempt_number,
        )
    )
    return rows


def get_attempt(
    session: Session,
    *,
    stage_execution_id: uuid.UUID,
    substage: str,
    revision: int | None = None,
    attempt_number: int | None = None,
) -> WorkflowSubstageExecution | None:
    query = select(WorkflowSubstageExecution).where(
        WorkflowSubstageExecution.stage_execution_id == stage_execution_id,
        WorkflowSubstageExecution.substage_key == substage.strip().upper(),
    )
    if revision is not None:
        query = query.where(
            WorkflowSubstageExecution.execution_revision == revision
        )
    if attempt_number is not None:
        query = query.where(
            WorkflowSubstageExecution.attempt_number == attempt_number
        )
    return session.scalar(
        query.order_by(
            WorkflowSubstageExecution.execution_revision.desc(),
            WorkflowSubstageExecution.attempt_number.desc(),
        ).limit(1)
    )


def usage_rows(
    session: Session, substage_ids: list[uuid.UUID]
) -> list[UsageRow]:
    if not substage_ids:
        return []
    rows = session.execute(
        select(
            LlmUsageRecord,
            LlmModel.provider,
            LlmModel.model_identifier,
        )
        .join(LlmModel, LlmModel.id == LlmUsageRecord.model_id)
        .where(LlmUsageRecord.substage_execution_id.in_(substage_ids))
        .order_by(LlmUsageRecord.created_at, LlmUsageRecord.attempt_number)
    ).all()
    return [
        UsageRow(record=record, provider=provider, model=model)
        for record, provider, model in rows
    ]


def validation_for(
    session: Session, substage_id: uuid.UUID
) -> tuple[list[ValidationFinding], list[ValidationCheck]]:
    findings = list(
        session.scalars(
            select(ValidationFinding)
            .where(ValidationFinding.substage_execution_id == substage_id)
            .order_by(ValidationFinding.created_at)
        )
    )
    checks = list(
        session.scalars(
            select(ValidationCheck)
            .where(ValidationCheck.substage_execution_id == substage_id)
            .order_by(ValidationCheck.area)
        )
    )
    return findings, checks

