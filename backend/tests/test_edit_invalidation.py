"""Editing results: user versions, mandatory re-validation, downstream invalidation."""

from __future__ import annotations

from sqlalchemy import func, select

from backend.app.db.models import (
    StageResultVersion,
    WorkflowArtifact,
    WorkflowRun,
    WorkflowStageExecution,
)
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.lifecycle_service import edit_stage_result
from backend.app.services.run_service import resume_run, start_run

DESCRIPTION = "Online store for clothes with a cart and checkout."


def _edited_technology_payload() -> dict:
    return {
        "technologies": [
            {
                "category": "Frontend",
                "recommended": "Vue",
                "description": "Progressive UI framework (user edit)",
                "rationale": "The user prefers Vue.",
                "advantages": ["Gentle learning curve"],
                "disadvantages": ["Smaller ecosystem"],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": ["Works with Vite"],
            },
            {
                "category": "Backend",
                "recommended": "FastAPI",
                "description": "Python web framework",
                "rationale": "Typed models.",
                "advantages": ["Async support"],
                "disadvantages": [],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": [],
            },
            {
                "category": "Database",
                "recommended": "PostgreSQL",
                "description": "Relational database",
                "rationale": "Integrity for orders.",
                "advantages": ["ACID"],
                "disadvantages": [],
                "limitations": [],
                "alternatives": [],
                "compatibility_notes": [],
            },
        ],
        "overall_justification": "Edited stack.",
    }


def _stages(run_id):
    with session_scope() as session:
        return list(
            session.scalars(
                select(WorkflowStageExecution)
                .where(WorkflowStageExecution.workflow_run_id == run_id)
                .order_by(WorkflowStageExecution.execution_order)
            )
        )


def test_edit_revalidates_and_invalidates_downstream() -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider())
    assert outcome.status == "COMPLETED"

    edited = edit_stage_result(
        outcome.run_id,
        "TECHNOLOGY_SELECTION",
        _edited_technology_payload(),
        provider=FakeProvider(),
        comment="Use Vue instead of React",
    )

    assert edited.version == 2
    assert edited.validation_outcome.value == "passed"

    stages = _stages(outcome.run_id)
    assert stages[1].status == "COMPLETED"
    assert stages[1].execution_revision == 2
    for stage in stages[2:]:
        assert stage.status == "INVALIDATED"
        assert stage.invalidated_at is not None
        assert stage.invalidation_reason
        assert stage.execution_revision == 2

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "PAUSED"
        assert run.pause_reason == "result_edited"

        versions = list(
            session.scalars(
                select(StageResultVersion)
                .join(
                    WorkflowStageExecution,
                    WorkflowStageExecution.id == StageResultVersion.stage_execution_id,
                )
                .where(
                    WorkflowStageExecution.workflow_run_id == outcome.run_id,
                    WorkflowStageExecution.stage_key == "TECHNOLOGY_SELECTION",
                )
                .order_by(StageResultVersion.version)
            )
        )
        assert [version.version for version in versions] == [1, 2]
        assert versions[1].author_type == "USER"
        assert versions[1].parent_version_id == versions[0].id
        assert versions[1].change_reason == "Use Vue instead of React"
        assert versions[1].content["generated_result"]["technologies"][0][
            "recommended"
        ] == "Vue"

        superseded = session.scalar(
            select(func.count())
            .select_from(WorkflowArtifact)
            .where(
                WorkflowArtifact.workflow_run_id == outcome.run_id,
                WorkflowArtifact.artifact_type == "RECOVERY_CONTEXT",
                WorkflowArtifact.storage_status == "SUPERSEDED",
            )
        )
        assert superseded == 6  # old snapshot of stage 2 plus stages 3-7


def test_resume_after_edit_regenerates_downstream() -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider())
    edit_stage_result(
        outcome.run_id,
        "TECHNOLOGY_SELECTION",
        _edited_technology_payload(),
        provider=FakeProvider(),
        comment="prefer Vue",
    )

    resumed = resume_run(outcome.run_id, FakeProvider())
    assert resumed.status == "COMPLETED"
    assert resumed.completed_stages == 7

    stages = _stages(outcome.run_id)
    assert all(stage.status == "COMPLETED" for stage in stages)
    assert stages[1].execution_revision == 2
    for stage in stages[2:]:
        assert stage.execution_revision == 2

    with session_scope() as session:
        versions = session.scalar(
            select(func.count()).select_from(StageResultVersion)
        )
        # stage 1: 1 version; stage 2: LLM + USER; stages 3-7: 2 each
        assert versions == 13


def test_edit_with_invalid_payload_changes_nothing() -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider())

    from pydantic import ValidationError
    import pytest

    with pytest.raises(ValidationError):
        edit_stage_result(
            outcome.run_id,
            "TECHNOLOGY_SELECTION",
            {"technologies": []},
            provider=FakeProvider(),
        )

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "COMPLETED"
        assert session.scalar(
            select(func.count()).select_from(StageResultVersion)
        ) == 7
