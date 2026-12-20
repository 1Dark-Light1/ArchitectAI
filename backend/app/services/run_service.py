"""Workflow orchestration entry points (create a run, resume, finalize)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from backend.workflow_context import TokenBudgetConfig, TokenCounter
from backend.workflow_engine import LLMProvider

from ..config import get_settings
from ..db import mapping
from ..db.fencing import current_fence
from ..db.repositories import auth as auth_repo
from ..db.repositories import events, operations, projects, runs
from ..db.repositories.projects import DEMO_EMAIL
from ..db.session import session_scope
from .operation_execution import enqueue_operation, execute_operation_sync
from .run_locks import command_scope, project_command_key, run_command_scope
from .workflow_executor import (
    ExecutionSummary,
    RunBusy,
    RunStateError,
    WorkflowExecutor,
    _provider_identity,
)


@dataclass(frozen=True)
class RunCreation:
    run_id: uuid.UUID
    project_id: uuid.UUID
    operation_id: uuid.UUID | None = None


@dataclass(frozen=True)
class RunOutcome:
    run_id: uuid.UUID
    project_id: uuid.UUID
    summary: ExecutionSummary

    @property
    def status(self) -> str:
        return self.summary.status

    @property
    def completed_stages(self) -> int:
        return self.summary.completed_stages

    @property
    def paused_for(self) -> str | None:
        return self.summary.paused_for

    @property
    def error(self) -> str | None:
        return self.summary.error


def create_run(
    *,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    description: str | None = None,
    approval_mode: str | None = None,
    retention_mode: str = "STANDARD",
    knowledge_mode: str = "baseline",
    provider_name: str | None = None,
    model_identifier: str | None = None,
    operation_id: uuid.UUID | None = None,
    operation_request_key: str | None = None,
    operation_request_hash: str | None = None,
    operation_baseline: dict | None = None,
) -> RunCreation:
    """Create a run and its seven stage rows without executing anything.

    ``description=None`` reuses the latest project description version.
    """
    if current_fence() is None:
        with command_scope(project_command_key(project_id)):
            return create_run(
                project_id=project_id,
                user_id=user_id,
                description=description,
                approval_mode=approval_mode,
                retention_mode=retention_mode,
                knowledge_mode=knowledge_mode,
                provider_name=provider_name,
                model_identifier=model_identifier,
                operation_id=operation_id,
                operation_request_key=operation_request_key,
                operation_request_hash=operation_request_hash,
                operation_baseline=operation_baseline,
            )
    settings = get_settings()
    mode = mapping.approval_mode(approval_mode or settings.approval_mode)
    snapshot_provider = provider_name or settings.llm_provider
    snapshot_model = model_identifier or settings.llm_model

    with session_scope() as session:
        user = auth_repo.get_user(session, user_id)
        if user is None:
            raise ValueError(f"User {user_id} does not exist.")
        project = projects.get_project(session, project_id)
        if project is None or project.deleted_at is not None:
            raise ValueError(f"Project {project_id} does not exist.")
        active = runs.get_active_run(session, project.id)
        if active is not None:
            raise ValueError(
                f"Project {project.id} already has an active run ({active.id})."
            )

        if description is not None and description.strip():
            description_row = projects.add_description(
                session,
                project_id=project.id,
                content=description.strip(),
                created_by=user.id,
            )
        else:
            description_row = projects.latest_description(session, project.id)
            if description_row is None:
                raise ValueError(
                    "The project has no description; provide one when starting a run."
                )

        run = runs.create_run(
            session,
            project_id=project.id,
            started_by=user.id,
            description_id=description_row.id,
            approval_mode=mode,
            retention_mode=retention_mode,
            knowledge_mode=knowledge_mode,
            config_snapshot={
                "provider": snapshot_provider,
                "model": snapshot_model,
                "base_url": settings.openai_base_url,
                "approval_mode": mode,
                "retention_mode": retention_mode,
                "knowledge_mode": knowledge_mode,
            },
        )
        runs.create_stage_executions(session, run)
        events.log_event(
            session,
            run_id=run.id,
            event_type=events.RUN_CREATED,
            description=f"Project description v{description_row.version}",
        )
        if operation_request_key and operation_request_hash:
            operations.create_operation(
                session,
                operation_id=operation_id,
                request_key=operation_request_key,
                request_hash=operation_request_hash,
                run_id=run.id,
                operation_type="START_RUN",
                baseline_state=operation_baseline or {},
            )
        return RunCreation(
            run_id=run.id,
            project_id=project.id,
            operation_id=operation_id,
        )


def start_run(
    *,
    description: str,
    provider: LLMProvider,
    project_id: uuid.UUID | None = None,
    project_name: str | None = None,
    user_email: str = DEMO_EMAIL,
    approval_mode: str | None = None,
    retention_mode: str = "STANDARD",
    knowledge_mode: str = "baseline",
    token_budget: TokenBudgetConfig | None = None,
    token_counter: TokenCounter | None = None,
) -> RunOutcome:
    """CLI entry point: create a run and execute it synchronously."""
    return _start_run_with_identity(
        description=description,
        provider=provider,
        project_id=project_id,
        project_name=project_name,
        user_email=user_email,
        user_id=None,
        approval_mode=approval_mode,
        retention_mode=retention_mode,
        knowledge_mode=knowledge_mode,
        token_budget=token_budget,
        token_counter=token_counter,
    )


def start_run_for_user(
    *,
    description: str | None,
    provider: LLMProvider,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    approval_mode: str | None = None,
    retention_mode: str = "STANDARD",
    knowledge_mode: str = "baseline",
    token_budget: TokenBudgetConfig | None = None,
    token_counter: TokenCounter | None = None,
) -> RunOutcome:
    """API entry point: create a run for an existing user and execute it."""
    return _start_run_with_identity(
        description=description,
        provider=provider,
        project_id=project_id,
        project_name=None,
        user_email=None,
        user_id=user_id,
        approval_mode=approval_mode,
        retention_mode=retention_mode,
        knowledge_mode=knowledge_mode,
        token_budget=token_budget,
        token_counter=token_counter,
    )


def _start_run_with_identity(
    *,
    description: str | None,
    provider: LLMProvider,
    project_id: uuid.UUID | None,
    project_name: str | None,
    user_email: str | None,
    user_id: uuid.UUID | None,
    approval_mode: str | None,
    retention_mode: str,
    knowledge_mode: str,
    token_budget: TokenBudgetConfig | None,
    token_counter: TokenCounter | None,
) -> RunOutcome:
    if description is not None and not description.strip():
        raise ValueError("A non-empty project description is required.")
    if project_id is None and (description is None or user_id is not None):
        raise ValueError("A description is required to create a new project.")

    provider_name, model_identifier = _provider_identity(provider)
    with session_scope() as session:
        if user_id is not None:
            user = auth_repo.get_user(session, user_id)
        else:
            user = projects.get_or_create_user(
                session, email=user_email or DEMO_EMAIL
            )
        if user is None:
            raise ValueError("The run owner does not exist.")
        if project_id is None:
            project = projects.create_project(
                session,
                owner_id=user.id,
                name=project_name or (description or "")[:120],
            )
            resolved_project_id = project.id
        else:
            project = projects.get_project(session, project_id)
            if project is None or project.deleted_at is not None:
                raise ValueError(f"Project {project_id} does not exist.")
            resolved_project_id = project.id
        resolved_user_id = user.id

    creation = create_run(
        project_id=resolved_project_id,
        user_id=resolved_user_id,
        description=description,
        approval_mode=approval_mode,
        retention_mode=retention_mode,
        knowledge_mode=knowledge_mode,
        provider_name=provider_name,
        model_identifier=model_identifier,
        operation_id=uuid.uuid4(),
        operation_request_key=f"cli-start:{uuid.uuid4()}",
        operation_request_hash="cli-start",
        operation_baseline={"run_status": "PENDING"},
    )
    if creation.operation_id is None:
        raise RuntimeError("The start operation was not created.")

    def action(lease):
        return resume_run(
            creation.run_id,
            provider,
            token_budget=token_budget,
            token_counter=token_counter,
            operation_id=creation.operation_id,
            run_lease=lease,
            execution_attempt=lease.execution_attempt or 1,
        )

    try:
        outcome = execute_operation_sync(
            creation.operation_id, creation.run_id, action
        )
    except Exception as error:
        _finalize_failure(creation.run_id, error)
        raise
    return RunOutcome(
        run_id=creation.run_id,
        project_id=creation.project_id,
        summary=outcome.summary,
    )


def resume_run(
    run_id: uuid.UUID,
    provider: LLMProvider,
    *,
    token_budget: TokenBudgetConfig | None = None,
    token_counter: TokenCounter | None = None,
    operation_id: uuid.UUID | None = None,
    run_lease=None,
    execution_attempt: int = 1,
) -> RunOutcome:
    """Continue an existing run from its first unfinished stage."""
    if run_lease is None and current_fence() is None:
        with session_scope() as session:
            run = runs.get_run(session, run_id)
            if run is None:
                raise ValueError(f"Run {run_id} does not exist.")
            if run.status == "CANCELLED":
                raise RunStateError(f"Run {run_id} was cancelled.")
            baseline = {
                "run_status": run.status,
                "pause_reason": run.pause_reason,
            }
        new_operation_id = operation_id or uuid.uuid4()
        enqueue_operation(
            run_id=run_id,
            operation_type="RESUME_RUN",
            operation_id=new_operation_id,
            request_key=f"resume:{run_id}:{uuid.uuid4()}",
            request_hash="direct-resume",
            baseline_state=baseline,
            log_queued=False,
        )

        def action(lease):
            return resume_run(
                run_id,
                provider,
                token_budget=token_budget,
                token_counter=token_counter,
                operation_id=new_operation_id,
                run_lease=lease,
                execution_attempt=lease.execution_attempt or 1,
            )

        return execute_operation_sync(new_operation_id, run_id, action)

    with session_scope() as session:
        run = runs.get_run(session, run_id)
        if run is None:
            raise ValueError(f"Run {run_id} does not exist.")
        if run.status == "CANCELLED":
            raise RunStateError(f"Run {run_id} was cancelled.")
        project_id = run.project_id

    executor = WorkflowExecutor(
        provider,
        token_budget=token_budget,
        token_counter=token_counter,
        operation_id=operation_id,
        execution_attempt=execution_attempt,
    )
    try:
        summary = executor.run(run_id, run_lease=run_lease)
    except RunBusy:
        raise
    except Exception as error:
        _finalize_failure(run_id, error)
        raise
    return RunOutcome(run_id=run_id, project_id=project_id, summary=summary)


def _finalize_failure(run_id: uuid.UUID, error: Exception) -> None:
    message = f"{type(error).__name__}: {error}"[:2000]
    with run_command_scope(run_id):
        with session_scope() as session:
            run = runs.get_run(session, run_id)
            if run is None:
                return
            # Cancellation and completion are terminal user-visible outcomes. A
            # queued operation that notices the cancellation must not turn the
            # run into FAILED, and an already-failed run must not duplicate the
            # failure event.
            if run.status in {"COMPLETED", "CANCELLED"}:
                return
            if run.status == "FAILED" and run.completed_at is not None:
                return
            for stage in run.workflow_stage_executions:
                if stage.status == "RUNNING":
                    runs.set_stage_status(session, stage, "FAILED", mark_completed=True)
            runs.set_run_status(
                session,
                run,
                "FAILED",
                mark_completed=True,
                error_message=message,
            )
            events.log_event(
                session,
                run_id=run_id,
                event_type=events.RUN_FAILED,
                description=message,
            )
