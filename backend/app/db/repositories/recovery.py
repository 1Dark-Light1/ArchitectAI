"""RECOVERY_CONTEXT artifacts and run-state reconstruction.

Every accepted stage stores a snapshot containing the full StageResult and both
ledgers. Old snapshots are marked ``SUPERSEDED`` instead of being deleted, so the
execution history stays available.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.workflow_context import (
    CaveatLedger,
    SourceRequirementLedger,
)
from backend.workflow_models import (
    ExecutionMetadata,
    PreliminaryReview,
    StageId,
    StageResult,
    SubstageExecution,
    ValidationOutcome,
    WorkflowStatus,
)

from ..mapping import (
    ARTIFACT_RECOVERY_CONTEXT,
    stage_id as stage_id_from_key,
    stage_key,
)
from ..models import (
    ProjectDescription,
    StageResultVersion,
    WorkflowArtifact,
    WorkflowRun,
    WorkflowStageExecution,
)
from .results import (
    OUTPUT_MODEL_BY_STAGE,
    current_version,
    latest_validation_artifact,
)


@dataclass
class RunState:
    project_description: str
    results_by_id: dict[StageId, StageResult[Any]] = field(default_factory=dict)
    completed_stages: list[StageResult[Any]] = field(default_factory=list)
    source_ledger: SourceRequirementLedger | None = None
    caveat_ledger: CaveatLedger | None = None


def _stage_result_model(stage_id: StageId):
    return OUTPUT_MODEL_BY_STAGE[stage_id]


def validate_stage_result_dump(payload: dict[str, Any]) -> StageResult[Any]:
    stage_id = StageId(payload["stage_id"])
    return StageResult[_stage_result_model(stage_id)].model_validate(payload)


def save_recovery_context(
    session: Session,
    *,
    stage_execution: WorkflowStageExecution,
    stage_result: StageResult[Any],
    source_ledger: SourceRequirementLedger,
    caveat_ledger: CaveatLedger,
) -> WorkflowArtifact:
    key = stage_execution.stage_key
    previous = session.scalars(
        select(WorkflowArtifact).where(
            WorkflowArtifact.workflow_run_id == stage_execution.workflow_run_id,
            WorkflowArtifact.artifact_type == ARTIFACT_RECOVERY_CONTEXT,
            WorkflowArtifact.storage_status == "ACTIVE",
            WorkflowArtifact.content["stage_key"].astext == key,
        )
    ).all()
    for artifact in previous:
        artifact.storage_status = "SUPERSEDED"

    artifact = WorkflowArtifact(
        workflow_run_id=stage_execution.workflow_run_id,
        substage_execution_id=None,
        artifact_type=ARTIFACT_RECOVERY_CONTEXT,
        content={
            "stage_key": key,
            "execution_revision": stage_execution.execution_revision,
            "stage_result": stage_result.model_dump(mode="json"),
            "source_ledger": source_ledger.model_dump(mode="json"),
            "caveat_ledger": caveat_ledger.model_dump(mode="json"),
            "saved_at": datetime.now(timezone.utc).isoformat(),
        },
        retention_mode=stage_execution.workflow_run.retention_mode,
        storage_status="ACTIVE",
    )
    session.add(artifact)
    session.flush()
    return artifact


def supersede_recovery_context(
    session: Session,
    *,
    run_id: uuid.UUID,
    stage_keys: list[str] | None = None,
) -> int:
    query = select(WorkflowArtifact).where(
        WorkflowArtifact.workflow_run_id == run_id,
        WorkflowArtifact.artifact_type == ARTIFACT_RECOVERY_CONTEXT,
        WorkflowArtifact.storage_status == "ACTIVE",
    )
    if stage_keys is not None:
        query = query.where(
            WorkflowArtifact.content["stage_key"].astext.in_(stage_keys)
        )
    superseded = 0
    for artifact in session.scalars(query):
        artifact.storage_status = "SUPERSEDED"
        superseded += 1
    return superseded


def load_recovery(
    session: Session,
    *,
    run_id: uuid.UUID,
    stage_key_value: str,
    revision: int,
) -> WorkflowArtifact | None:
    return session.scalar(
        select(WorkflowArtifact)
        .where(
            WorkflowArtifact.workflow_run_id == run_id,
            WorkflowArtifact.artifact_type == ARTIFACT_RECOVERY_CONTEXT,
            WorkflowArtifact.storage_status == "ACTIVE",
            WorkflowArtifact.content["stage_key"].astext == stage_key_value,
            WorkflowArtifact.content["execution_revision"].astext == str(revision),
        )
        .order_by(WorkflowArtifact.created_at.desc())
        .limit(1)
    )


def _synthetic_execution_metadata() -> ExecutionMetadata:
    return ExecutionMetadata(
        provider="reconstructed",
        substages=[
            SubstageExecution(name=name, duration_seconds=0.0, attempts=[])
            for name in ("analysis", "generation", "validation")
        ],
    )


def reconstruct_stage_result(
    session: Session, stage_execution: WorkflowStageExecution
) -> StageResult[Any]:
    """Rebuild a StageResult from version content + validation artifact."""
    version = current_version(session, stage_execution)
    if version is None:
        raise ValueError(
            f"Stage {stage_execution.stage_key} has no current version to rebuild."
        )
    validation_artifact = latest_validation_artifact(
        session,
        stage_execution_id=stage_execution.id,
        revision=stage_execution.execution_revision,
    )
    if validation_artifact is None:
        raise ValueError(
            f"Stage {stage_execution.stage_key} has no validation artifact to rebuild."
        )
    content = version.content or {}
    payload = {
        "stage_id": stage_execution.stage_key.lower(),
        "stage_name": stage_execution.stage_key.replace("_", " ").title(),
        "status": WorkflowStatus.COMPLETED.value,
        "validation_outcome": ValidationOutcome.PASSED.value,
        "version": version.version,
        "created_at": version.created_at.isoformat(),
        "updated_at": version.created_at.isoformat(),
        "input_summary": content.get("input_summary") or "reconstructed",
        "analysis": content["analysis"],
        "generated_result": content["generated_result"],
        "validation": validation_artifact.content,
        "assumptions": list(version.assumptions or []),
        "warnings": list(version.warnings or []),
        "errors": [],
        "execution_metadata": _synthetic_execution_metadata().model_dump(mode="json"),
    }
    return validate_stage_result_dump(payload)


def _replay_ledgers(
    project_description: str,
    results: list[StageResult[Any]],
) -> tuple[SourceRequirementLedger, CaveatLedger]:
    source_ledger = SourceRequirementLedger.from_description(project_description)
    caveat_ledger = CaveatLedger()
    for result in results:
        if result.stage_id is StageId.PROJECT_ANALYSIS:
            source_ledger = source_ledger.with_project_analysis(
                result.generated_result
            )
        caveat_ledger = caveat_ledger.with_stage_result(result, source_ledger)
    return source_ledger, caveat_ledger


def rebuild_ledgers(
    project_description: str,
    results_list: list[StageResult[Any]],
) -> tuple[SourceRequirementLedger, CaveatLedger]:
    """Deterministically rebuild ledgers from accepted stage results."""
    return _replay_ledgers(project_description, results_list)


def load_run_state(session: Session, run: WorkflowRun) -> RunState:
    description_row = (
        session.get(ProjectDescription, run.project_description_id)
        if run.project_description_id is not None
        else None
    )
    if description_row is None:
        raise ValueError("The workflow run has no project description.")

    stages = list(
        session.scalars(
            select(WorkflowStageExecution)
            .where(WorkflowStageExecution.workflow_run_id == run.id)
            .order_by(WorkflowStageExecution.execution_order)
        )
    )
    state = RunState(project_description=description_row.content)
    last_artifact: WorkflowArtifact | None = None

    for stage in stages:
        if stage.status != "COMPLETED":
            break
        artifact = load_recovery(
            session,
            run_id=run.id,
            stage_key_value=stage.stage_key,
            revision=stage.execution_revision,
        )
        if artifact is not None:
            stage_result = validate_stage_result_dump(
                artifact.content["stage_result"]
            )
            last_artifact = artifact
        else:
            stage_result = reconstruct_stage_result(session, stage)

        state.results_by_id[stage_id_from_key(stage.stage_key)] = stage_result
        state.completed_stages.append(stage_result)

    if last_artifact is not None and state.completed_stages:
        last_stage_id = state.completed_stages[-1].stage_id
        if last_artifact.content.get("stage_key") == stage_key(last_stage_id):
            state.source_ledger = SourceRequirementLedger.model_validate(
                last_artifact.content["source_ledger"]
            )
            state.caveat_ledger = CaveatLedger.model_validate(
                last_artifact.content["caveat_ledger"]
            )
        else:
            last_artifact = None

    if state.source_ledger is None or state.caveat_ledger is None:
        source_ledger, caveat_ledger = _replay_ledgers(
            state.project_description, state.completed_stages
        )
        state.source_ledger = source_ledger
        state.caveat_ledger = caveat_ledger

    return state
