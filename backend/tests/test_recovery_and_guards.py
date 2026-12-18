"""Crash recovery, request replay, advisory locking and cancellation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text

from backend.app.db.models import (
    LlmUsageRecord,
    StageResultVersion,
    WorkflowRun,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from backend.app.db.session import get_engine, session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.lifecycle_service import approve_stage
from backend.app.services.recovery_service import (
    cancel_run,
    recover_interrupted_runs,
)
from backend.app.services.run_service import resume_run, start_run
from backend.app.services.workflow_executor import (
    RunBusy,
    RunStateError,
    WorkflowExecutor,
)

DESCRIPTION = "Analytics dashboard for a small business."


class CrashProvider(FakeProvider):
    """Simulates a process crash on the Nth provider call."""

    def __init__(self, crash_on_call: int) -> None:
        super().__init__()
        self.crash_on_call = crash_on_call

    def complete(self, system_prompt, user_prompt, *, max_tokens):
        if len(self.calls) + 1 == self.crash_on_call:
            self.calls.append("CRASH")
            raise SystemExit("simulated backend crash")
        return super().complete(system_prompt, user_prompt, max_tokens=max_tokens)


class CountingProvider(FakeProvider):
    def __init__(self) -> None:
        super().__init__()
        self.call_count = 0

    def complete(self, system_prompt, user_prompt, *, max_tokens):
        self.call_count += 1
        return super().complete(system_prompt, user_prompt, max_tokens=max_tokens)


def _crash_during_second_stage() -> tuple:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )
    approve_stage(outcome.run_id, "PROJECT_ANALYSIS")

    crashing = CrashProvider(crash_on_call=3)  # analysis, generation, then crash
    with pytest.raises(SystemExit):
        resume_run(outcome.run_id, crashing)

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "RUNNING"  # the crash left it running
        stage = session.scalar(
            select(WorkflowStageExecution).where(
                WorkflowStageExecution.workflow_run_id == outcome.run_id,
                WorkflowStageExecution.stage_key == "TECHNOLOGY_SELECTION",
            )
        )
        assert stage is not None
        assert stage.status == "RUNNING"
        stored = session.scalars(
            select(WorkflowSubstageExecution).where(
                WorkflowSubstageExecution.stage_execution_id == stage.id,
                WorkflowSubstageExecution.raw_response.is_not(None),
            )
        ).all()
        assert len(stored) == 2  # analysis and generation answers survived
    return outcome.run_id


def test_recovery_marks_stale_run_paused_and_replays_without_new_calls() -> None:
    run_id = _crash_during_second_stage()

    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        assert run is not None
        run.heartbeat_at = datetime.now(timezone.utc) - timedelta(hours=1)

    recovered = recover_interrupted_runs(stale_after_seconds=120)
    assert run_id in recovered

    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        assert run is not None
        assert run.status == "PAUSED"
        assert run.pause_reason == "interrupted_after_restart"

    counting = CountingProvider()
    outcome = resume_run(run_id, counting)

    # analysis + generation were replayed from stored answers, only validation
    # reached the provider.
    assert counting.call_count == 1
    assert outcome.status == "NEEDS_REVIEW"
    assert outcome.paused_for == "TECHNOLOGY_SELECTION"

    with session_scope() as session:
        stage = session.scalar(
            select(WorkflowStageExecution).where(
                WorkflowStageExecution.workflow_run_id == run_id,
                WorkflowStageExecution.stage_key == "TECHNOLOGY_SELECTION",
            )
        )
        assert stage is not None
        usage_rows = session.scalar(
            select(func.count())
            .select_from(LlmUsageRecord)
            .join(
                WorkflowSubstageExecution,
                WorkflowSubstageExecution.id
                == LlmUsageRecord.substage_execution_id,
            )
            .where(WorkflowSubstageExecution.stage_execution_id == stage.id)
        )
        assert usage_rows == 3  # no duplicated rows for replayed attempts


def test_recovery_skips_actively_locked_run() -> None:
    run_id = _crash_during_second_stage()

    with get_engine().connect() as lock_connection:
        lock_connection.execute(
            text("select pg_advisory_lock(hashtextextended(:key, 0))"), {"key": str(run_id)}
        )
        try:
            recovered = recover_interrupted_runs(stale_after_seconds=0)
        finally:
            lock_connection.execute(
                text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
                {"key": str(run_id)},
            )
            lock_connection.commit()

    assert run_id not in recovered

    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        assert run is not None
        assert run.status == "RUNNING"


def test_executor_refuses_when_lock_is_held() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )

    with get_engine().connect() as lock_connection:
        lock_connection.execute(
            text("select pg_advisory_lock(hashtextextended(:key, 0))"),
            {"key": str(outcome.run_id)},
        )
        try:
            with pytest.raises(RunBusy):
                WorkflowExecutor(FakeProvider()).run(outcome.run_id)
        finally:
            lock_connection.execute(
                text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
                {"key": str(outcome.run_id)},
            )
            lock_connection.commit()


def test_cancel_prevents_resume() -> None:
    outcome = start_run(
        description=DESCRIPTION,
        provider=FakeProvider(),
        approval_mode="MANUAL",
    )
    cancel_run(outcome.run_id)

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None
        assert run.status == "CANCELLED"

    with pytest.raises(RunStateError, match="cancelled"):
        resume_run(outcome.run_id, FakeProvider())


def test_cancel_rejects_completed_run() -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider())
    with pytest.raises(ValueError, match="not active"):
        cancel_run(outcome.run_id)


def test_executor_on_completed_run_is_a_no_op() -> None:
    outcome = start_run(description=DESCRIPTION, provider=FakeProvider())

    summary = WorkflowExecutor(FakeProvider()).run(outcome.run_id)

    assert summary.status == "COMPLETED"
    with session_scope() as session:
        assert session.scalar(
            select(func.count()).select_from(StageResultVersion)
        ) == 7
