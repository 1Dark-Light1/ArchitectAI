"""End-to-end persistence tests for a full automatic workflow run."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from backend.app.db import mapping
from backend.app.db.models import (
    BackgroundOperation,
    LlmUsageRecord,
    ProjectDescription,
    StageResult as StageResultRow,
    StageResultVersion,
    ValidationCheck,
    WorkflowArtifact,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from backend.app.db.repositories import projects as projects_repo
from backend.app.db.repositories import runs as runs_repo
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.run_service import start_run

DESCRIPTION = (
    "I want an online store for clothes with registration, a product catalog, "
    "a shopping cart and checkout."
)


def _count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_full_run_is_persisted() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        project_name="Test shop",
    )

    assert outcome.status == "COMPLETED"
    assert outcome.completed_stages == 7

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "COMPLETED"
        assert run.approval_mode == "AUTOMATIC"
        assert run.started_at is not None and run.completed_at is not None
        assert run.project_description_id is not None
        assert run.config_snapshot["model"] == "fake-model"

        stages = list(
            session.scalars(
                select(WorkflowStageExecution)
                .where(WorkflowStageExecution.workflow_run_id == outcome.run_id)
                .order_by(WorkflowStageExecution.execution_order)
            )
        )
        assert [stage.stage_key for stage in stages] == list(
            mapping.STAGE_KEY_BY_ID.values()
        )
        assert all(stage.status == "COMPLETED" for stage in stages)
        assert all(stage.approval_status == "NOT_REQUIRED" for stage in stages)
        assert all(stage.started_at and stage.completed_at for stage in stages)

        assert _count(session, WorkflowSubstageExecution) == 21
        assert _count(session, StageResultRow) == 7
        assert _count(session, StageResultVersion) == 7
        assert _count(session, ValidationCheck) == 35
        # analysis + generation + validation + recovery snapshot per stage
        assert _count(session, WorkflowArtifact) == 28
        assert _count(session, LlmUsageRecord) == 21
        assert _count(session, WorkflowEvent) == 25

        version = session.scalar(select(StageResultVersion))
        assert version is not None
        assert version.author_type == "LLM"
        operation = session.scalar(
            select(BackgroundOperation).where(
                BackgroundOperation.run_id == outcome.run_id
            )
        )
        assert operation is not None
        assert version.source_operation_id == operation.operation_id
        assert all(
            row.execution_attempt == operation.execution_attempt
            for row in session.scalars(select(WorkflowSubstageExecution))
        )
        assert set(version.content) >= {"analysis", "generated_result"}
        assert len(version.assumptions) >= 1

        usage = list(session.scalars(select(LlmUsageRecord)))
        assert all(record.substage_execution_id is not None for record in usage)
        assert all(record.request_status == "SUCCESS" for record in usage)

        substages = list(session.scalars(select(WorkflowSubstageExecution)))
        assert all(row.raw_response for row in substages)

        recovery_artifacts = list(
            session.scalars(
                select(WorkflowArtifact).where(
                    WorkflowArtifact.artifact_type == "RECOVERY_CONTEXT"
                )
            )
        )
        assert len(recovery_artifacts) == 7
        assert {row.content["stage_key"] for row in recovery_artifacts} == set(
            mapping.STAGE_KEY_BY_ID.values()
        )
        assert all(row.storage_status == "ACTIVE" for row in recovery_artifacts)


def test_failed_generation_marks_run_and_stage_failed() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(fail_on="TechnologySelectionOutput"),
    )

    assert outcome.status == "FAILED"
    assert outcome.summary.failed_stage_key == "TECHNOLOGY_SELECTION"
    assert outcome.error

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "FAILED"
        assert run.error_message

        stages = list(
            session.scalars(
                select(WorkflowStageExecution)
                .where(WorkflowStageExecution.workflow_run_id == outcome.run_id)
                .order_by(WorkflowStageExecution.execution_order)
            )
        )
        assert stages[0].status == "COMPLETED"
        assert stages[1].status == "FAILED"
        assert stages[1].approval_status == "REJECTED"
        assert all(stage.status == "PENDING" for stage in stages[2:])

        # Failed attempts are stored too: the analysis of stage 2 succeeded,
        # its generation raised before returning an answer.
        failed_rows = list(
            session.scalars(
                select(WorkflowSubstageExecution).where(
                    WorkflowSubstageExecution.status == "FAILED"
                )
            )
        )
        assert failed_rows
        assert all(row.error_message for row in failed_rows)

        usage = list(
            session.scalars(
                select(LlmUsageRecord).where(
                    LlmUsageRecord.workflow_run_id == outcome.run_id
                )
            )
        )
        assert any(record.request_status == "FAILED" for record in usage)
        assert all(record.substage_execution_id is not None for record in usage)


def test_project_cannot_start_a_second_active_run() -> None:
    with session_scope() as session:
        user = projects_repo.get_or_create_user(session)
        project = projects_repo.create_project(
            session, owner_id=user.id, name="Busy project"
        )
        runs_repo.create_run(
            session,
            project_id=project.id,
            started_by=user.id,
            description_id=None,
            approval_mode="AUTOMATIC",
            config_snapshot={},
        )
        project_id = project.id

    with pytest.raises(ValueError, match="active run"):
        start_run(
            description=DESCRIPTION,
            provider=FakeProvider(),
            project_id=project_id,
        )


def test_new_run_on_completed_project_creates_next_description_version() -> None:
    first = start_run(description=DESCRIPTION, provider=FakeProvider())
    start_run(
        description=DESCRIPTION + " Add a wish list.",
        provider=FakeProvider(),
        project_id=first.project_id,
    )

    with session_scope() as session:
        versions = list(
            session.scalars(
                select(ProjectDescription.version)
                .where(ProjectDescription.project_id == first.project_id)
                .order_by(ProjectDescription.version)
            )
        )
        assert versions == [1, 2]
