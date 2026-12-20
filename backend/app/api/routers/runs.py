"""Workflow run endpoints: create (background), inspect, resume, cancel."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from fastapi import APIRouter, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ...core.errors import ApiError
from ...db.models import (
    LlmUsageRecord,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from ...db.repositories import operations as operations_repo
from ...db.repositories import results as results_repo
from ...db.repositories import retrieval_snapshots as snapshots_repo
from ...db.repositories import runs as runs_repo
from ...db.session import session_scope
from ...services.recovery_service import cancel_run
from ...services.operation_execution import (
    enqueue_operation,
    fail_queued_operation,
)
from ...services.run_service import create_run, resume_run
from ...services.workflow_executor import _provider_identity
from ..dependencies import (
    CurrentUser,
    DbSession,
    LLMProviderDep,
    OwnedProject,
    OwnedRun,
)
from ..schemas.runs import (
    RetrievalSnapshotResponse,
    RunKnowledgeResponse,
    CancelResponse,
    EventListResponse,
    EventResponse,
    RunAcceptedResponse,
    RunCreate,
    RunDetailResponse,
    RunListItem,
    RunResultsResponse,
    StageResultResponse,
    StageSummary,
    UsageSummary,
    ValidationPayload,
)

router = APIRouter(tags=["runs"])

ACTIVE_STATUSES = ("PENDING", "RUNNING", "PAUSED", "NEEDS_REVIEW")


def _hash_request(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _start_request_key(
    user_id: uuid.UUID, project_id: uuid.UUID, idempotency_key: str
) -> str:
    return f"start:{user_id}:{project_id}:{idempotency_key}"


def _resume_request_key(run: WorkflowRun) -> str:
    fingerprint = {
        "status": run.status,
        "pause_reason": run.pause_reason,
        "stages": [
            [stage.stage_key, stage.status, stage.execution_revision]
            for stage in sorted(
                run.workflow_stage_executions,
                key=lambda item: item.execution_order,
            )
        ],
    }
    return f"resume:{run.id}:{_hash_request(fingerprint)}"


def _accepted_status(status_value: str) -> str:
    if status_value in {"SUCCEEDED", "FAILED", "RECOVERY_REQUIRED"}:
        return status_value
    return "QUEUED"


def _ensure_no_other_active_operation(
    session, run_id: uuid.UUID, request_key: str
) -> None:
    active = operations_repo.active_for_run(session, run_id)
    if active is not None and active.request_key != request_key:
        raise ApiError(
            409,
            "operation_conflict",
            "Another background operation is already active for this run.",
            {"operation_id": str(active.operation_id)},
        )


def _mark_operation_submit_failure(
    operation_id: uuid.UUID,
    run_id: uuid.UUID,
    message: str,
    *,
    fail_run: bool,
) -> None:
    fail_queued_operation(
        operation_id,
        run_id,
        message,
        fail_run=fail_run,
    )


def _stages(session, run_id: uuid.UUID) -> list[WorkflowStageExecution]:
    return list(
        session.scalars(
            select(WorkflowStageExecution)
            .where(WorkflowStageExecution.workflow_run_id == run_id)
            .order_by(WorkflowStageExecution.execution_order)
        )
    )


def _usage(session, run_id: uuid.UUID) -> UsageSummary:
    row = session.execute(
        select(
            func.count(LlmUsageRecord.id),
            func.coalesce(func.sum(LlmUsageRecord.input_tokens), 0),
            func.coalesce(func.sum(LlmUsageRecord.output_tokens), 0),
            func.coalesce(func.sum(LlmUsageRecord.estimated_cost), 0),
        ).where(LlmUsageRecord.workflow_run_id == run_id)
    ).one()
    return UsageSummary(
        requests=int(row[0] or 0),
        input_tokens=int(row[1] or 0),
        output_tokens=int(row[2] or 0),
        estimated_cost_usd=float(row[3] or 0),
    )


def _substage_counts(
    session, stages: list[WorkflowStageExecution]
) -> dict[uuid.UUID, dict[str, int]]:
    if not stages:
        return {}
    rows = session.execute(
        select(
            WorkflowSubstageExecution.stage_execution_id,
            WorkflowSubstageExecution.status,
            func.count(),
        )
        .where(
            WorkflowSubstageExecution.stage_execution_id.in_(
                [stage.id for stage in stages]
            )
        )
        .group_by(
            WorkflowSubstageExecution.stage_execution_id,
            WorkflowSubstageExecution.status,
        )
    ).all()
    counts: dict[uuid.UUID, dict[str, int]] = {}
    for stage_id, substage_status, count in rows:
        counts.setdefault(stage_id, {})[substage_status] = int(count)
    return counts


def _stage_summary(session, stage: WorkflowStageExecution, counts: dict[str, int]) -> StageSummary:
    version = results_repo.current_version(session, stage)
    return StageSummary(
        stage_key=stage.stage_key,
        status=stage.status,
        approval_status=stage.approval_status,
        execution_revision=stage.execution_revision,
        started_at=stage.started_at,
        completed_at=stage.completed_at,
        version=version.version if version else None,
        substages_total=sum(counts.values()),
        substages_completed=counts.get("COMPLETED", 0),
        substages_failed=counts.get("FAILED", 0),
    )


def _run_detail(session, run) -> RunDetailResponse:
    stages = _stages(session, run.id)
    counts = _substage_counts(session, stages)
    snapshot = run.config_snapshot or {}
    return RunDetailResponse(
        id=run.id,
        project_id=run.project_id,
        status=run.status,
        approval_mode=run.approval_mode,
        retention_mode=run.retention_mode,
        knowledge_mode=run.knowledge_mode,
        pause_reason=run.pause_reason,
        error_message=run.error_message,
        created_at=run.created_at,
        started_at=run.started_at,
        completed_at=run.completed_at,
        config={
            key: snapshot.get(key)
            for key in (
                "provider", "model", "approval_mode", "retention_mode", "knowledge_mode",
            )
        },
        stages=[
            _stage_summary(session, stage, counts.get(stage.id, {}))
            for stage in stages
        ],
        usage=_usage(session, run.id),
    )


@router.post(
    "/projects/{project_id}/runs",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RunAcceptedResponse,
)
def start_run(
    payload: RunCreate,
    project: OwnedProject,
    user: CurrentUser,
    session: DbSession,
    provider: LLMProviderDep,
    request: Request,
) -> RunAcceptedResponse:
    idempotency_key = (request.headers.get("Idempotency-Key") or "").strip()
    if not idempotency_key:
        raise ApiError(
            400,
            "idempotency_key_required",
            "The Idempotency-Key header is required when starting a run.",
        )
    request_key = _start_request_key(user.id, project.id, idempotency_key)
    request_hash = _hash_request(payload.model_dump(mode="json"))
    existing = operations_repo.get_by_request_key(session, request_key)
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409,
                "idempotency_conflict",
                "The Idempotency-Key was already used with a different payload.",
                {"operation_id": str(existing.operation_id)},
            )
        return RunAcceptedResponse(
            run_id=existing.run_id,
            status=_accepted_status(existing.status),
            operation_id=existing.operation_id,
            message="The run request is already known and was not started again.",
        )

    active = runs_repo.get_active_run(session, project.id)
    if active is not None:
        raise ApiError(
            409,
            "active_run_exists",
            "The project already has an active run.",
            {"run_id": str(active.id)},
        )

    provider_name, model_identifier = _provider_identity(provider)
    operation_id = uuid.uuid4()
    try:
        creation = create_run(
            project_id=project.id,
            user_id=user.id,
            description=payload.description,
            approval_mode=payload.approval_mode,
            retention_mode=payload.retention_mode,
            knowledge_mode=payload.knowledge_mode,
            provider_name=provider_name,
            model_identifier=model_identifier,
            operation_id=operation_id,
            operation_request_key=request_key,
            operation_request_hash=request_hash,
            operation_baseline={"run_status": "PENDING"},
        )
    except ValueError as error:
        raise ApiError(400, "bad_request", str(error)) from error
    except IntegrityError:
        # A concurrent request with the same Idempotency-Key won the unique
        # insert. Return that operation instead of creating a second run.
        with session_scope() as recovery_session:
            existing = operations_repo.get_by_request_key(
                recovery_session, request_key
            )
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ApiError(
                        409,
                        "idempotency_conflict",
                        "The Idempotency-Key was already used with a different payload.",
                        {"operation_id": str(existing.operation_id)},
                    )
                return RunAcceptedResponse(
                    run_id=existing.run_id,
                    status=_accepted_status(existing.status),
                    operation_id=existing.operation_id,
                    message="The run request is already known and was not started again.",
                )
            # A concurrent start with a different key created the project's
            # active run first; report the same conflict as the read path.
            active_run = runs_repo.get_active_run(recovery_session, project.id)
        if active_run is not None:
            raise ApiError(
                409,
                "active_run_exists",
                "The project already has an active run.",
                {"run_id": str(active_run.id)},
            )
        raise
    _ensure_no_other_active_operation(session, creation.run_id, request_key)

    manager = request.app.state.execution_manager
    result = manager.submit(
        operation_id,
        creation.run_id,
        lambda lease: resume_run(
            creation.run_id,
            provider,
            operation_id=operation_id,
            run_lease=lease,
        ),
    )
    if not result.accepted:
        message = f"Background operation was not accepted: {result.reason}"
        _mark_operation_submit_failure(
            operation_id,
            creation.run_id,
            message,
            fail_run=True,
        )
        raise ApiError(503, "queue_unavailable", message)
    return RunAcceptedResponse(
        run_id=creation.run_id,
        status="QUEUED",
        operation_id=operation_id,
    )


@router.get(
    "/projects/{project_id}/runs",
    response_model=list[RunListItem],
)
def list_project_runs(
    project: OwnedProject,
    session: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[RunListItem]:
    runs_list = list(
        session.scalars(
            select(WorkflowRun)
            .where(WorkflowRun.project_id == project.id)
            .order_by(WorkflowRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    items: list[RunListItem] = []
    for run in runs_list:
        completed = session.scalar(
            select(func.count())
            .select_from(WorkflowStageExecution)
            .where(
                WorkflowStageExecution.workflow_run_id == run.id,
                WorkflowStageExecution.status == "COMPLETED",
            )
        )
        items.append(
            RunListItem(
                id=run.id,
                status=run.status,
                approval_mode=run.approval_mode,
                pause_reason=run.pause_reason,
                created_at=run.created_at,
                started_at=run.started_at,
                completed_at=run.completed_at,
                completed_stages=int(completed or 0),
            )
        )
    return items


@router.get("/runs/{run_id}", response_model=RunDetailResponse)
def get_run(
    run: OwnedRun,
    session: DbSession,
) -> RunDetailResponse:
    return _run_detail(session, run)


@router.get("/runs/{run_id}/results", response_model=RunResultsResponse)
def get_run_results(
    run: OwnedRun,
    session: DbSession,
) -> RunResultsResponse:
    stages = _stages(session, run.id)
    payload: list[StageResultResponse] = []
    for stage in stages:
        version = results_repo.current_version(session, stage)
        artifact = results_repo.latest_validation_artifact(
            session,
            stage_execution_id=stage.id,
            revision=stage.execution_revision,
        )
        validation = None
        if artifact is not None:
            validation = ValidationPayload.model_validate(artifact.content)
        payload.append(
            StageResultResponse(
                stage_key=stage.stage_key,
                status=stage.status,
                approval_status=stage.approval_status,
                execution_revision=stage.execution_revision,
                version=version.version if version else None,
                content=dict(version.content) if version else {},
                warnings=list(version.warnings or []) if version else [],
                assumptions=list(version.assumptions or []) if version else [],
                validation=validation,
            )
        )
    return RunResultsResponse(run_id=run.id, status=run.status, stages=payload)


@router.get("/runs/{run_id}/knowledge-snapshot", response_model=RunKnowledgeResponse)
def get_run_knowledge_snapshot(
    run: OwnedRun,
    session: DbSession,
) -> RunKnowledgeResponse:
    """The Knowledge Base context(s) this run's stages were given (history included)."""
    return RunKnowledgeResponse(
        run_id=run.id,
        knowledge_mode=run.knowledge_mode,
        snapshots=[
            RetrievalSnapshotResponse(
                id=row.id,
                stage_key=row.stage_key,
                mode=row.mode,
                algorithm_version=row.algorithm_version,
                catalog_fingerprint=row.catalog_fingerprint,
                content_sha256=row.content_sha256,
                token_estimate=row.token_estimate,
                created_at=row.created_at,
                superseded_at=row.superseded_at,
                snapshot=dict(row.snapshot),
            )
            for row in snapshots_repo.list_for_run(session, run.id)
        ],
    )


@router.get("/runs/{run_id}/events", response_model=EventListResponse)
def get_run_events(
    run: OwnedRun,
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> EventListResponse:
    total = session.scalar(
        select(func.count())
        .select_from(WorkflowEvent)
        .where(WorkflowEvent.workflow_run_id == run.id)
    )
    events = list(
        session.scalars(
            select(WorkflowEvent)
            .where(WorkflowEvent.workflow_run_id == run.id)
            .order_by(WorkflowEvent.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    stage_keys = {
        stage.id: stage.stage_key
        for stage in _stages(session, run.id)
    }
    return EventListResponse(
        run_id=run.id,
        total=int(total or 0),
        items=[
            EventResponse(
                id=event.id,
                event_type=event.event_type,
                description=event.description,
                stage_key=(
                    stage_keys.get(event.stage_execution_id)
                    if event.stage_execution_id
                    else None
                ),
                metadata=event.metadata_ or {},
                created_at=event.created_at,
            )
            for event in events
        ],
    )


@router.post(
    "/runs/{run_id}/resume",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RunAcceptedResponse,
)
def resume(
    run: OwnedRun,
    session: DbSession,
    provider: LLMProviderDep,
    request: Request,
) -> RunAcceptedResponse:
    if run.status in {"COMPLETED", "CANCELLED"}:
        raise ApiError(
            409,
            "invalid_state",
            f"A {run.status.lower()} run cannot be resumed.",
        )
    if run.status == "RUNNING":
        raise ApiError(409, "run_busy", "The run is already executing.")

    request_key = _resume_request_key(run)
    request_hash = _hash_request(
        {
            "run_id": str(run.id),
            "status": run.status,
            "pause_reason": run.pause_reason,
        }
    )
    existing = operations_repo.get_by_request_key(session, request_key)
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409,
                "idempotency_conflict",
                "The resume request is already known with different state.",
            )
        return RunAcceptedResponse(
            run_id=run.id,
            status=_accepted_status(existing.status),
            operation_id=existing.operation_id,
            message="The resume request is already known.",
        )
    _ensure_no_other_active_operation(session, run.id, request_key)
    operation_id = uuid.uuid4()
    try:
        enqueue_operation(
            run_id=run.id,
            operation_type="RESUME_RUN",
            operation_id=operation_id,
            request_key=request_key,
            request_hash=request_hash,
            baseline_state={
                "run_status": run.status,
                "pause_reason": run.pause_reason,
            },
        )
    except IntegrityError:
        # The unique request key or the one-active-operation-per-run index
        # rejected a concurrent insert. Resolve it to the winning operation.
        with session_scope() as recovery_session:
            existing = operations_repo.get_by_request_key(
                recovery_session, request_key
            )
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ApiError(
                        409,
                        "idempotency_conflict",
                        "The resume request is already known with different state.",
                    )
                return RunAcceptedResponse(
                    run_id=run.id,
                    status=_accepted_status(existing.status),
                    operation_id=existing.operation_id,
                    message="The resume request is already known.",
                )
            active = operations_repo.active_for_run(recovery_session, run.id)
        if active is not None:
            raise ApiError(
                409,
                "operation_conflict",
                "Another background operation is already active for this run.",
                {"operation_id": str(active.operation_id)},
            )
        raise
    manager = request.app.state.execution_manager
    result = manager.submit(
        operation_id,
        run.id,
        lambda lease: resume_run(
            run.id,
            provider,
            operation_id=operation_id,
            run_lease=lease,
        ),
    )
    if not result.accepted:
        message = f"Background operation was not accepted: {result.reason}"
        _mark_operation_submit_failure(
            operation_id,
            run.id,
            message,
            fail_run=False,
        )
        raise ApiError(503, "queue_unavailable", message)
    return RunAcceptedResponse(
        run_id=run.id,
        status="QUEUED",
        operation_id=operation_id,
    )


@router.post("/runs/{run_id}/cancel", response_model=CancelResponse)
def cancel(
    run: OwnedRun,
) -> CancelResponse:
    if run.status not in ACTIVE_STATUSES:
        raise ApiError(
            409,
            "invalid_state",
            f"A {run.status.lower()} run cannot be cancelled.",
        )
    cancel_run(run.id)
    return CancelResponse(run_id=run.id)
