"""Stage endpoints: detail, approve, reject, edit (background), regenerate."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Query, Request, status
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...core.errors import ApiError
from ...db import mapping
from ...db.models import StageResultVersion, WorkflowSubstageExecution
from ...db.repositories import operations as operations_repo
from ...db.repositories import results as results_repo
from ...db.repositories import substages as substages_repo
from ...db.repositories.usage_summary import summarize_usage
from ...db.session import session_scope
from ...services.lifecycle_service import (
    approve_stage,
    edit_stage_result,
    regenerate_stage,
    reject_stage,
)
from ...services.operation_execution import (
    enqueue_operation,
    fail_queued_operation,
)
from ..dependencies import (
    CurrentUser,
    DbSession,
    LLMProviderDep,
    OwnedRun,
    OwnedStage,
)
from ..schemas.stages import (
    ApprovalResponse,
    ApproveRequest,
    EditStageRequest,
    RejectRequest,
    StageAcceptedResponse,
    StageDetailResponse,
    StageVersionInfo,
    SubstageInfo,
)
from ..schemas.substages import (
    SubstageAttempt,
    SubstageDetailResponse,
    SubstageHistoryResponse,
    SubstageValidation,
    ValidationCheckItem,
    ValidationFindingItem,
)
from ..schemas.usage import UsageSummary

router = APIRouter(tags=["stages"])


def _hash_request(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _accepted_status(value: str) -> str:
    if value in {"SUCCEEDED", "FAILED", "RECOVERY_REQUIRED"}:
        return value
    return "QUEUED"


def _ensure_no_other_active_operation(session, run_id, request_key) -> None:
    active = operations_repo.active_for_run(session, run_id)
    if active is not None and active.request_key != request_key:
        raise ApiError(
            409,
            "operation_conflict",
            "Another background operation is already active for this run.",
            {"operation_id": str(active.operation_id)},
        )


def _fail_operation(
    operation_id: uuid.UUID, run_id: uuid.UUID, message: str
) -> None:
    fail_queued_operation(
        operation_id,
        run_id,
        message,
        fail_run=False,
    )


def _resolve_operation_conflict(
    request_key: str, request_hash: str, run_id: uuid.UUID
):
    """Resolve a lost insert race to the replay or the active operation."""
    with session_scope() as session:
        winner = operations_repo.get_by_request_key(session, request_key)
        if winner is not None and winner.request_hash != request_hash:
            raise ApiError(
                409,
                "idempotency_conflict",
                "The request is already known with a different payload.",
                {"operation_id": str(winner.operation_id)},
            )
        active = (
            None
            if winner is not None
            else operations_repo.active_for_run(session, run_id)
        )
    return winner, active


def _stage_detail(session, stage) -> StageDetailResponse:
    version = results_repo.current_version(session, stage)
    artifact = results_repo.latest_validation_artifact(
        session,
        stage_execution_id=stage.id,
        revision=stage.execution_revision,
    )
    versions = list(
        session.scalars(
            select(StageResultVersion)
            .where(StageResultVersion.stage_execution_id == stage.id)
            .order_by(StageResultVersion.version)
        )
    )
    substages = list(
        session.scalars(
            select(WorkflowSubstageExecution)
            .where(WorkflowSubstageExecution.stage_execution_id == stage.id)
            .order_by(
                WorkflowSubstageExecution.execution_revision,
                WorkflowSubstageExecution.attempt_number,
            )
        )
    )
    return StageDetailResponse(
        stage_key=stage.stage_key,
        status=stage.status,
        approval_status=stage.approval_status,
        approval_comment=stage.approval_comment,
        execution_revision=stage.execution_revision,
        version=version.version if version else None,
        content=dict(version.content) if version else {},
        warnings=list(version.warnings or []) if version else [],
        assumptions=list(version.assumptions or []) if version else [],
        validation=dict(artifact.content) if artifact else None,
        versions=[
            StageVersionInfo(
                version=item.version,
                author_type=item.author_type,
                author_user_id=item.author_user_id,
                change_reason=item.change_reason,
                created_at=item.created_at,
            )
            for item in versions
        ],
        substages=[
            SubstageInfo(
                substage_key=item.substage_key,
                status=item.status,
                execution_revision=item.execution_revision,
                attempt_number=item.attempt_number,
                started_at=item.started_at,
                completed_at=item.completed_at,
                error_message=item.error_message,
                has_raw_response=item.raw_response is not None,
            )
            for item in substages
        ],
    )


@router.get(
    "/runs/{run_id}/stages/{stage_key}",
    response_model=StageDetailResponse,
)
def get_stage(
    stage: OwnedStage,
    session: DbSession,
) -> StageDetailResponse:
    return _stage_detail(session, stage)


def _as_state_conflict(error: ValueError) -> ApiError:
    return ApiError(409, "invalid_state", str(error))


@router.post(
    "/runs/{run_id}/stages/{stage_key}/approve",
    response_model=ApprovalResponse,
)
def approve(
    stage: OwnedStage,
    payload: ApproveRequest,
    run: OwnedRun,
    user: CurrentUser,
) -> ApprovalResponse:
    try:
        approve_stage(
            run.id,
            stage.stage_key,
            comment=payload.comment,
            user_email=user.email,
        )
    except ValueError as error:
        raise _as_state_conflict(error) from error
    return ApprovalResponse(
        run_id=run.id,
        stage_key=stage.stage_key,
        approval_status="APPROVED",
        message="Stage approved. Resume the run to continue.",
    )


@router.post(
    "/runs/{run_id}/stages/{stage_key}/reject",
    response_model=ApprovalResponse,
)
def reject(
    stage: OwnedStage,
    payload: RejectRequest,
    run: OwnedRun,
    user: CurrentUser,
) -> ApprovalResponse:
    try:
        reject_stage(
            run.id,
            stage.stage_key,
            comment=payload.comment,
            user_email=user.email,
        )
    except ValueError as error:
        raise _as_state_conflict(error) from error
    return ApprovalResponse(
        run_id=run.id,
        stage_key=stage.stage_key,
        approval_status="REJECTED",
        message="Stage rejected. Edit or regenerate it before continuing.",
    )


@router.patch(
    "/runs/{run_id}/stages/{stage_key}",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=StageAcceptedResponse,
)
def edit_stage(
    stage: OwnedStage,
    payload: EditStageRequest,
    run: OwnedRun,
    session: DbSession,
    provider: LLMProviderDep,
    request: Request,
) -> StageAcceptedResponse:
    if stage.status != "COMPLETED":
        raise ApiError(
            409,
            "invalid_state",
            "Only completed stages can be edited.",
        )
    stage_id = mapping.stage_id(stage.stage_key)
    output_model = results_repo.OUTPUT_MODEL_BY_STAGE[stage_id]
    try:
        output_model.model_validate(payload.payload)
    except ValidationError as error:
        raise ApiError(
            422,
            "validation_error",
            "The payload does not match the stage output schema.",
            jsonable_encoder(error.errors()),
        ) from error

    new_payload: dict[str, Any] = dict(payload.payload)
    comment = payload.comment
    stage_key_value = stage.stage_key
    run_id = run.id
    request_hash = _hash_request(
        {"payload": new_payload, "comment": comment}
    )
    request_key = (
        f"edit:{run_id}:{stage_key_value}:"
        f"{stage.execution_revision}:{request_hash}"
    )
    existing = operations_repo.get_by_request_key(session, request_key)
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409,
                "idempotency_conflict",
                "The edit request is already known with a different payload.",
            )
        return StageAcceptedResponse(
            run_id=run_id,
            stage_key=stage_key_value,
            status=_accepted_status(existing.status),
            operation_id=existing.operation_id,
            message="The edit request is already known.",
        )
    _ensure_no_other_active_operation(session, run_id, request_key)
    operation_id = uuid.uuid4()
    try:
        enqueue_operation(
            run_id=run_id,
            operation_type="EDIT_STAGE",
            operation_id=operation_id,
            request_key=request_key,
            request_hash=request_hash,
            stage_key=stage_key_value,
            expected_revision=stage.execution_revision + 1,
            baseline_state={
                "run_status": run.status,
                "pause_reason": run.pause_reason,
                "stage_revision": stage.execution_revision,
            },
            payload={"payload": new_payload, "comment": comment},
        )
    except IntegrityError:
        winner, active = _resolve_operation_conflict(
            request_key, request_hash, run_id
        )
        if winner is not None:
            return StageAcceptedResponse(
                run_id=run_id,
                stage_key=stage_key_value,
                status=_accepted_status(winner.status),
                operation_id=winner.operation_id,
                message="The edit request is already known.",
            )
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
        run_id,
        lambda lease: edit_stage_result(
            run_id,
            stage_key_value,
            new_payload,
            provider=provider,
            comment=comment,
            operation_id=operation_id,
            execution_attempt=lease.execution_attempt or 1,
        ),
    )
    if not result.accepted:
        message = f"Background operation was not accepted: {result.reason}"
        _fail_operation(operation_id, run_id, message)
        raise ApiError(503, "queue_unavailable", message)
    return StageAcceptedResponse(
        run_id=run_id,
        stage_key=stage_key_value,
        status="QUEUED",
        operation_id=operation_id,
        message="Edit accepted: the result will be re-validated in the background.",
    )


@router.post(
    "/runs/{run_id}/stages/{stage_key}/regenerate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=StageAcceptedResponse,
)
def regenerate(
    stage: OwnedStage,
    run: OwnedRun,
    session: DbSession,
    provider: LLMProviderDep,
    request: Request,
) -> StageAcceptedResponse:
    if stage.approval_status != "REJECTED" and stage.status != "FAILED":
        raise ApiError(
            409,
            "invalid_state",
            "Only a rejected or failed stage can be regenerated.",
        )
    stage_key_value = stage.stage_key
    run_id = run.id
    request_hash = _hash_request(
        {
            "run_id": str(run_id),
            "stage_key": stage_key_value,
            "revision": stage.execution_revision,
            "approval": stage.approval_status,
            "status": stage.status,
        }
    )
    request_key = (
        f"regenerate:{run_id}:{stage_key_value}:"
        f"{stage.execution_revision}:{request_hash}"
    )
    existing = operations_repo.get_by_request_key(session, request_key)
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ApiError(
                409,
                "idempotency_conflict",
                "The regeneration request is already known with different state.",
            )
        return StageAcceptedResponse(
            run_id=run_id,
            stage_key=stage_key_value,
            status=_accepted_status(existing.status),
            operation_id=existing.operation_id,
            message="The regeneration request is already known.",
        )
    _ensure_no_other_active_operation(session, run_id, request_key)
    operation_id = uuid.uuid4()
    try:
        enqueue_operation(
            run_id=run_id,
            operation_type="REGENERATE_STAGE",
            operation_id=operation_id,
            request_key=request_key,
            request_hash=request_hash,
            stage_key=stage_key_value,
            expected_revision=stage.execution_revision + 1,
            baseline_state={
                "run_status": run.status,
                "pause_reason": run.pause_reason,
                "stage_revision": stage.execution_revision,
                "stage_status": stage.status,
                "approval_status": stage.approval_status,
            },
        )
    except IntegrityError:
        winner, active = _resolve_operation_conflict(
            request_key, request_hash, run_id
        )
        if winner is not None:
            return StageAcceptedResponse(
                run_id=run_id,
                stage_key=stage_key_value,
                status=_accepted_status(winner.status),
                operation_id=winner.operation_id,
                message="The regeneration request is already known.",
            )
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
        run_id,
        lambda lease: regenerate_stage(
            run_id,
            stage_key_value,
            provider=provider,
            operation_id=operation_id,
            run_lease=lease,
            execution_attempt=lease.execution_attempt or 1,
        ),
    )
    if not result.accepted:
        message = f"Background operation was not accepted: {result.reason}"
        _fail_operation(operation_id, run_id, message)
        raise ApiError(503, "queue_unavailable", message)
    return StageAcceptedResponse(
        run_id=run_id,
        stage_key=stage_key_value,
        status="QUEUED",
        operation_id=operation_id,
        message="Regeneration accepted for background execution.",
    )


def _duration_ms(started, completed) -> int | None:
    if started is None or completed is None:
        return None
    return int((completed - started).total_seconds() * 1000)


def _grouped_usage(session, rows) -> dict[uuid.UUID, dict]:
    grouped: dict[uuid.UUID, list] = defaultdict(list)
    for row in rows:
        substage_id = row.record.substage_execution_id
        if substage_id is not None:
            grouped[substage_id].append(row)
    return {substage_id: summarize_usage(items) for substage_id, items in grouped.items()}


def _attempt_schema(
    row: WorkflowSubstageExecution,
    usage: dict | None,
    *,
    current_revision: int,
    include_raw: bool,
) -> SubstageAttempt:
    return SubstageAttempt(
        substage_key=row.substage_key,
        execution_revision=row.execution_revision,
        attempt_number=row.attempt_number,
        status=row.status,
        started_at=row.started_at,
        completed_at=row.completed_at,
        duration_ms=_duration_ms(row.started_at, row.completed_at),
        error_code=row.error_code,
        error_message=row.error_message,
        has_raw_response=row.raw_response is not None,
        is_current_revision=row.execution_revision == current_revision,
        usage=(
            UsageSummary.model_validate(usage) if usage else UsageSummary()
        ),
        raw_response=row.raw_response if include_raw else None,
    )


@router.get(
    "/runs/{run_id}/stages/{stage_key}/substages",
    response_model=SubstageHistoryResponse,
)
def list_substage_attempts(
    stage: OwnedStage,
    run: OwnedRun,
    session: DbSession,
    include_raw: bool = Query(default=False),
) -> SubstageHistoryResponse:
    rows = substages_repo.list_attempts(session, stage.id)
    usage = _grouped_usage(
        session, substages_repo.usage_rows(session, [row.id for row in rows])
    )
    return SubstageHistoryResponse(
        run_id=run.id,
        stage_key=stage.stage_key,
        include_raw=include_raw,
        items=[
            _attempt_schema(
                row,
                usage.get(row.id),
                current_revision=stage.execution_revision,
                include_raw=include_raw,
            )
            for row in rows
        ],
    )


@router.get(
    "/runs/{run_id}/stages/{stage_key}/substages/{substage_key}",
    response_model=SubstageDetailResponse,
)
def get_substage_attempt(
    stage: OwnedStage,
    run: OwnedRun,
    substage_key: str,
    session: DbSession,
    revision: int | None = Query(default=None, ge=1),
    attempt: int | None = Query(default=None, ge=1),
) -> SubstageDetailResponse:
    row = substages_repo.get_attempt(
        session,
        stage_execution_id=stage.id,
        substage=substage_key,
        revision=revision,
        attempt_number=attempt,
    )
    if row is None:
        raise ApiError(404, "not_found", "Substage attempt not found.")

    usage = _grouped_usage(
        session, substages_repo.usage_rows(session, [row.id])
    ).get(row.id)
    base = _attempt_schema(
        row,
        usage,
        current_revision=stage.execution_revision,
        include_raw=True,
    )

    validation = None
    if row.substage_key == "VALIDATION":
        findings, checks = substages_repo.validation_for(session, row.id)
        validation = SubstageValidation(
            checks=[
                ValidationCheckItem(
                    area=check.area,
                    status=check.status,
                    details=check.details,
                )
                for check in checks
            ],
            findings=[
                ValidationFindingItem(
                    severity=finding.severity,
                    finding_type=finding.finding_type,
                    message=finding.message,
                    details=finding.details or {},
                    is_resolved=finding.is_resolved,
                    created_at=finding.created_at,
                )
                for finding in findings
            ],
        )

    return SubstageDetailResponse(
        **base.model_dump(),
        validation=validation,
    )
