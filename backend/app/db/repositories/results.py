"""Stage results, versions, validation output and per-substage artifacts."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.workflow_definitions import STAGES
from backend.workflow_models import PreliminaryReview, StageId, StageResult

from ..mapping import (
    ARTIFACT_ANALYSIS,
    ARTIFACT_GENERATION,
    ARTIFACT_VALIDATION,
    finding_severity,
    finding_type,
    review_area,
    review_check_status,
)
from ..models import (
    StageResult as StageResultRow,
)
from ..models import (
    StageResultVersion,
    ValidationCheck,
    ValidationFinding,
    WorkflowArtifact,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from .substages import latest_substage

SCHEMA_VERSION = "2.0"

OUTPUT_MODEL_BY_STAGE = {
    stage.id: stage.substages[1].output_model for stage in STAGES
}


def _jsonable(model: Any) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    return dict(model)


def get_result_row(
    session: Session, stage_execution_id: uuid.UUID
) -> StageResultRow | None:
    return session.scalar(
        select(StageResultRow).where(
            StageResultRow.stage_execution_id == stage_execution_id
        )
    )


def current_version(
    session: Session, stage_execution: WorkflowStageExecution
) -> StageResultVersion | None:
    row = get_result_row(session, stage_execution.id)
    if row is None or row.current_version_id is None:
        return None
    return session.get(StageResultVersion, row.current_version_id)


def _next_version_number(session: Session, result_row: StageResultRow) -> int:
    current = session.scalar(
        select(func.coalesce(func.max(StageResultVersion.version), 0)).where(
            StageResultVersion.stage_result_id == result_row.id
        )
    )
    return int(current) + 1


def _upsert_result_row(
    session: Session, stage_execution: WorkflowStageExecution
) -> StageResultRow:
    row = get_result_row(session, stage_execution.id)
    if row is None:
        row = StageResultRow(stage_execution_id=stage_execution.id)
        session.add(row)
        session.flush()
    return row


def _artifact_exists(
    session: Session, substage_id: uuid.UUID, artifact_type: str
) -> bool:
    return (
        session.scalar(
            select(WorkflowArtifact.id).where(
                WorkflowArtifact.substage_execution_id == substage_id,
                WorkflowArtifact.artifact_type == artifact_type,
            )
        )
        is not None
    )


def add_artifact(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    substage_execution_id: uuid.UUID | None,
    artifact_type: str,
    content: dict[str, Any],
) -> WorkflowArtifact | None:
    if substage_execution_id is not None and _artifact_exists(
        session, substage_execution_id, artifact_type
    ):
        return None
    artifact = WorkflowArtifact(
        workflow_run_id=stage_execution.workflow_run_id,
        substage_execution_id=substage_execution_id,
        artifact_type=artifact_type,
        content=content,
        retention_mode=stage_execution.workflow_run.retention_mode,
    )
    session.add(artifact)
    session.flush()
    return artifact


def store_validation_review(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    validation_substage: WorkflowSubstageExecution,
    review: PreliminaryReview,
) -> None:
    existing = session.scalar(
        select(ValidationFinding.id)
        .where(ValidationFinding.substage_execution_id == validation_substage.id)
        .limit(1)
    )
    if existing is None:
        for finding in review.findings:
            session.add(
                ValidationFinding(
                    substage_execution_id=validation_substage.id,
                    severity=finding_severity(finding.severity),
                    finding_type=finding_type(finding.category),
                    message=finding.description,
                    details={
                        "related_requirement_ids": list(
                            finding.related_requirement_ids
                        )
                    },
                )
            )
        for check in review.checks:
            session.add(
                ValidationCheck(
                    substage_execution_id=validation_substage.id,
                    area=review_area(check.area),
                    status=review_check_status(check.status),
                    details=check.details,
                )
            )
    add_artifact(
        session,
        stage_execution=stage_execution,
        substage_execution_id=validation_substage.id,
        artifact_type=ARTIFACT_VALIDATION,
        content=_jsonable(review),
    )
    session.flush()


def save_stage_result(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    stage_result: StageResult[Any],
    source_operation_id: uuid.UUID | None = None,
) -> StageResultVersion:
    """Persist an LLM-produced stage result; idempotent per generation attempt."""
    analysis_row = latest_substage(
        session, stage_execution=stage_execution, substage="analysis"
    )
    generation_row = latest_substage(
        session, stage_execution=stage_execution, substage="generation"
    )
    validation_row = latest_substage(
        session, stage_execution=stage_execution, substage="validation"
    )
    if generation_row is None or validation_row is None:
        raise ValueError("Generation/validation substages must be executed first.")

    result_row = _upsert_result_row(session, stage_execution)
    if source_operation_id is not None:
        existing_for_operation = session.scalar(
            select(StageResultVersion).where(
                StageResultVersion.stage_execution_id == stage_execution.id,
                StageResultVersion.source_operation_id == source_operation_id,
            )
        )
        if existing_for_operation is not None:
            store_validation_review(
                session,
                stage_execution=stage_execution,
                validation_substage=validation_row,
                review=stage_result.validation,
            )
            return existing_for_operation
    existing = session.scalar(
        select(StageResultVersion).where(
            StageResultVersion.stage_result_id == result_row.id,
            StageResultVersion.source_substage_execution_id == generation_row.id,
        )
    )
    if existing is not None:
        # The same generation attempt was already persisted (crash/replay).
        if source_operation_id is not None and existing.source_operation_id is None:
            existing.source_operation_id = source_operation_id
        store_validation_review(
            session,
            stage_execution=stage_execution,
            validation_substage=validation_row,
            review=stage_result.validation,
        )
        return existing

    parent = (
        session.get(StageResultVersion, result_row.current_version_id)
        if result_row.current_version_id is not None
        else None
    )
    version = StageResultVersion(
        stage_result_id=result_row.id,
        stage_execution_id=stage_execution.id,
        version=_next_version_number(session, result_row),
        content={
            "analysis": _jsonable(stage_result.analysis),
            "generated_result": _jsonable(stage_result.generated_result),
            "input_summary": stage_result.input_summary,
        },
        schema_version=SCHEMA_VERSION,
        author_type="LLM",
        source_substage_execution_id=generation_row.id,
        source_operation_id=source_operation_id,
        parent_version_id=parent.id if parent is not None else None,
        input_versions={},
        warnings=list(stage_result.warnings),
        assumptions=list(stage_result.assumptions),
    )
    session.add(version)
    session.flush()
    result_row.current_version_id = version.id

    if analysis_row is not None:
        add_artifact(
            session,
            stage_execution=stage_execution,
            substage_execution_id=analysis_row.id,
            artifact_type=ARTIFACT_ANALYSIS,
            content=_jsonable(stage_result.analysis),
        )
        if generation_row is not None:
            add_artifact(
                session,
                stage_execution=stage_execution,
                substage_execution_id=generation_row.id,
                artifact_type=ARTIFACT_GENERATION,
                content=_jsonable(stage_result.generated_result),
            )
    store_validation_review(
        session,
        stage_execution=stage_execution,
        validation_substage=validation_row,
        review=stage_result.validation,
    )
    session.flush()
    return version


def save_user_version(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    generated_result: Any,
    user_id: uuid.UUID,
    comment: str,
    input_versions: dict[str, Any] | None = None,
    source_operation_id: uuid.UUID | None = None,
) -> StageResultVersion:
    """Append a user-edited version of a completed stage result."""
    if source_operation_id is not None:
        existing = session.scalar(
            select(StageResultVersion).where(
                StageResultVersion.stage_execution_id == stage_execution.id,
                StageResultVersion.source_operation_id == source_operation_id,
            )
        )
        if existing is not None:
            return existing
    result_row = get_result_row(session, stage_execution.id)
    if result_row is None or result_row.current_version_id is None:
        raise ValueError("The stage has no stored result to edit.")
    parent = session.get(StageResultVersion, result_row.current_version_id)
    if parent is None:
        raise ValueError("The current version of the stage result is missing.")

    content = dict(parent.content or {})
    content["generated_result"] = _jsonable(generated_result)
    version = StageResultVersion(
        stage_result_id=result_row.id,
        stage_execution_id=stage_execution.id,
        version=_next_version_number(session, result_row),
        content=content,
        schema_version=parent.schema_version,
        author_type="USER",
        author_user_id=user_id,
        source_substage_execution_id=None,
        source_operation_id=source_operation_id,
        parent_version_id=parent.id,
        input_versions=input_versions or {},
        change_reason=comment,
        warnings=list(parent.warnings or []),
        assumptions=list(parent.assumptions or []),
    )
    session.add(version)
    session.flush()
    result_row.current_version_id = version.id
    return version


def latest_validation_artifact(
    session: Session,
    *,
    stage_execution_id: uuid.UUID,
    revision: int | None = None,
) -> WorkflowArtifact | None:
    query = (
        select(WorkflowArtifact)
        .join(
            WorkflowSubstageExecution,
            WorkflowSubstageExecution.id == WorkflowArtifact.substage_execution_id,
        )
        .where(
            WorkflowSubstageExecution.stage_execution_id == stage_execution_id,
            WorkflowArtifact.artifact_type == ARTIFACT_VALIDATION,
        )
        .order_by(WorkflowArtifact.created_at.desc())
        .limit(1)
    )
    if revision is not None:
        query = query.where(WorkflowSubstageExecution.execution_revision == revision)
    return session.scalar(query)


def stage_ids_in_order() -> list[StageId]:
    return [stage.id for stage in STAGES]
