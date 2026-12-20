"""Workflow run and stage execution persistence."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.workflow_definitions import STAGES

from ..mapping import stage_key
from ..models import WorkflowRun, WorkflowStageExecution

_UNSET = object()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_run(
    session: Session,
    *,
    project_id: uuid.UUID,
    started_by: uuid.UUID,
    description_id: uuid.UUID | None,
    approval_mode: str,
    config_snapshot: dict,
    retention_mode: str = "STANDARD",
    knowledge_mode: str = "baseline",
) -> WorkflowRun:
    run = WorkflowRun(
        project_id=project_id,
        started_by=started_by,
        project_description_id=description_id,
        approval_mode=approval_mode,
        config_snapshot=config_snapshot,
        retention_mode=retention_mode,
        knowledge_mode=knowledge_mode,
        status="PENDING",
    )
    session.add(run)
    session.flush()
    return run


def create_stage_executions(
    session: Session, run: WorkflowRun
) -> list[WorkflowStageExecution]:
    rows: list[WorkflowStageExecution] = []
    for order, stage in enumerate(STAGES, start=1):
        row = WorkflowStageExecution(
            workflow_run_id=run.id,
            stage_key=stage_key(stage.id),
            execution_order=order,
            execution_revision=1,
            status="PENDING",
            approval_status="NOT_REQUIRED",
        )
        session.add(row)
        rows.append(row)
    session.flush()
    return rows


def get_run(session: Session, run_id: uuid.UUID) -> WorkflowRun | None:
    return session.get(WorkflowRun, run_id)


def get_stage_execution(
    session: Session, run_id: uuid.UUID, key: str
) -> WorkflowStageExecution | None:
    return session.scalar(
        select(WorkflowStageExecution).where(
            WorkflowStageExecution.workflow_run_id == run_id,
            WorkflowStageExecution.stage_key == key,
        )
    )


def get_active_run(
    session: Session, project_id: uuid.UUID
) -> WorkflowRun | None:
    from ..mapping import ACTIVE_RUN_STATUSES

    return session.scalar(
        select(WorkflowRun).where(
            WorkflowRun.project_id == project_id,
            WorkflowRun.status.in_(ACTIVE_RUN_STATUSES),
        )
    )


def set_run_status(
    session: Session,
    run: WorkflowRun,
    status: str,
    *,
    error_message: str | object = _UNSET,
    mark_started: bool = False,
    mark_completed: bool = False,
) -> None:
    now = _now()
    run.status = status
    if mark_started and run.started_at is None:
        run.started_at = now
    if mark_completed:
        # The schema requires completed_at >= started_at when completed_at is
        # set. A run cancelled or failed before its first stage never received
        # a started_at, so anchor it at the terminal timestamp.
        if run.started_at is None:
            run.started_at = now
        run.completed_at = now
    if error_message is not _UNSET:
        run.error_message = error_message  # type: ignore[assignment]
    run.heartbeat_at = now


def set_stage_status(
    session: Session,
    stage: WorkflowStageExecution,
    status: str,
    *,
    mark_started: bool = False,
    mark_completed: bool = False,
) -> None:
    stage.status = status
    stage.updated_at = _now()
    if mark_started and stage.started_at is None:
        stage.started_at = _now()
    if mark_completed:
        stage.completed_at = _now()


def touch_heartbeat(session: Session, run: WorkflowRun) -> None:
    run.heartbeat_at = _now()
