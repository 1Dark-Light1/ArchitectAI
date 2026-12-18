"""Manual approval workflow tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from backend.app.db.models import (
    WorkflowArtifact,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.lifecycle_service import (
    approve_stage,
    reject_stage,
    regenerate_stage,
)
from backend.app.services.run_service import resume_run, start_run

DESCRIPTION = "Event platform for students with registrations and notifications."


def _stages(run_id):
    with session_scope() as session:
        return list(
            session.scalars(
                select(WorkflowStageExecution)
                .where(WorkflowStageExecution.workflow_run_id == run_id)
                .order_by(WorkflowStageExecution.execution_order)
            )
        )


def _mark_stage_failed(run_id, stage_key: str = "TECHNOLOGY_SELECTION") -> None:
    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        stage = session.scalar(
            select(WorkflowStageExecution).where(
                WorkflowStageExecution.workflow_run_id == run_id,
                WorkflowStageExecution.stage_key == stage_key,
            )
        )
        assert run is not None and stage is not None
        stage.status = "FAILED"
        stage.approval_status = "NOT_REQUIRED"
        stage.completed_at = datetime.now(timezone.utc)
        run.status = "FAILED"
        run.pause_reason = None
        run.completed_at = datetime.now(timezone.utc)


def test_manual_run_pauses_after_first_stage() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )

    assert outcome.status == "NEEDS_REVIEW"
    assert outcome.completed_stages == 1
    assert outcome.paused_for == "PROJECT_ANALYSIS"

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.pause_reason == "approval_required"
        assert session.scalar(
            select(func.count()).select_from(WorkflowSubstageExecution)
        ) == 3
        assert session.scalar(
            select(func.count()).select_from(WorkflowArtifact)
        ) == 4  # analysis + generation + validation + recovery
        assert session.scalar(
            select(func.count()).select_from(WorkflowEvent)
        ) == 7

    stages = _stages(outcome.run_id)
    assert stages[0].status == "COMPLETED"
    assert stages[0].approval_status == "PENDING"
    assert all(stage.status == "PENDING" for stage in stages[1:])


def test_resume_without_approval_does_not_advance() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )

    second = resume_run(outcome.run_id, FakeProvider())

    assert second.status == "NEEDS_REVIEW"
    assert second.completed_stages == 1
    stages = _stages(outcome.run_id)
    assert all(stage.status == "PENDING" for stage in stages[1:])


def test_approve_records_decision_and_resume_advances() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )

    approve_stage(
        outcome.run_id,
        "PROJECT_ANALYSIS",
        comment="Requirements look complete.",
    )
    resumed = resume_run(outcome.run_id, FakeProvider())

    assert resumed.status == "NEEDS_REVIEW"
    assert resumed.completed_stages == 2
    assert resumed.paused_for == "TECHNOLOGY_SELECTION"

    stages = _stages(outcome.run_id)
    assert stages[0].approval_status == "APPROVED"
    assert stages[0].approval_comment == "Requirements look complete."
    assert stages[0].approved_version_id is not None
    assert stages[0].approved_by is not None
    assert stages[0].approved_at is not None
    assert stages[1].approval_status == "PENDING"


def test_approve_is_not_repeatable() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )
    approve_stage(outcome.run_id, "PROJECT_ANALYSIS")
    with pytest.raises(ValueError, match="already been approved"):
        approve_stage(outcome.run_id, "PROJECT_ANALYSIS")


def test_manual_full_approval_cycle_completes() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )
    stage_keys = [
        "PROJECT_ANALYSIS",
        "TECHNOLOGY_SELECTION",
        "ARCHITECTURE_DESIGN",
        "DATABASE_DESIGN",
        "API_DESIGN",
        "SECURITY_ANALYSIS",
        "DEVELOPMENT_PLAN",
    ]
    for index, key in enumerate(stage_keys):
        assert outcome.status == "NEEDS_REVIEW"
        assert outcome.paused_for == key
        approve_stage(outcome.run_id, key, comment=f"approved {index}")
        outcome = resume_run(outcome.run_id, FakeProvider())

    assert outcome.status == "COMPLETED"
    assert outcome.completed_stages == 7
    stages = _stages(outcome.run_id)
    assert all(stage.approval_status == "APPROVED" for stage in stages)


def test_reject_requires_comment_and_blocks_next_stage() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )
    approve_stage(outcome.run_id, "PROJECT_ANALYSIS")
    outcome = resume_run(outcome.run_id, FakeProvider())

    with pytest.raises(ValueError, match="comment is required"):
        reject_stage(outcome.run_id, "TECHNOLOGY_SELECTION", comment="   ")

    reject_stage(
        outcome.run_id,
        "TECHNOLOGY_SELECTION",
        comment="Wrong stack, regenerate.",
    )

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "PAUSED"
        assert run.pause_reason == "stage_rejected"

    stages = _stages(outcome.run_id)
    rejected = stages[1]
    assert rejected.approval_status == "REJECTED"
    assert rejected.approval_comment == "Wrong stack, regenerate."
    assert rejected.approved_version_id is None
    assert rejected.approved_by is None
    assert rejected.approved_at is None
    assert stages[2].status == "PENDING"

    blocked = resume_run(outcome.run_id, FakeProvider())
    assert blocked.status == "PAUSED"
    assert blocked.paused_for == "TECHNOLOGY_SELECTION"
    assert blocked.completed_stages == 2
    assert _stages(outcome.run_id)[2].status == "PENDING"


def test_regenerate_rejected_stage_reruns_it() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )
    approve_stage(outcome.run_id, "PROJECT_ANALYSIS")
    outcome = resume_run(outcome.run_id, FakeProvider())
    reject_stage(outcome.run_id, "TECHNOLOGY_SELECTION", comment="redo")

    outcome = regenerate_stage(
        outcome.run_id, "TECHNOLOGY_SELECTION", provider=FakeProvider()
    )

    assert outcome is not None
    assert outcome.status == "NEEDS_REVIEW"
    assert outcome.paused_for == "TECHNOLOGY_SELECTION"

    stages = _stages(outcome.run_id)
    assert stages[1].status == "COMPLETED"
    assert stages[1].execution_revision == 2
    assert stages[1].approval_status == "PENDING"
    assert stages[2].status == "PENDING"

    with session_scope() as session:
        versions = session.scalar(
            select(func.count()).select_from(
                select(
                    WorkflowArtifact.id
                ).where(
                    WorkflowArtifact.workflow_run_id == outcome.run_id,
                    WorkflowArtifact.artifact_type == "RECOVERY_CONTEXT",
                    WorkflowArtifact.storage_status == "ACTIVE",
                ).subquery()
            )
        )
        assert versions == 2


def test_regenerate_failed_stage_reruns_it_and_invalidates_downstream() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="AUTOMATIC",
    )
    assert outcome.status == "COMPLETED"

    _mark_stage_failed(outcome.run_id)

    regenerated = regenerate_stage(
        outcome.run_id, "TECHNOLOGY_SELECTION", provider=FakeProvider()
    )

    assert regenerated is not None
    assert regenerated.status == "COMPLETED"
    assert regenerated.completed_stages == 7

    stages = _stages(outcome.run_id)
    assert stages[1].status == "COMPLETED"
    assert stages[1].execution_revision == 2
    assert stages[1].approval_status == "NOT_REQUIRED"
    for stage in stages[2:]:
        assert stage.status == "COMPLETED"
        assert stage.execution_revision == 2

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "COMPLETED"
        assert run.pause_reason is None
