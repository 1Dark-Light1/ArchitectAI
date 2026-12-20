"""Stage-by-stage workflow executor with crash-safe persistence.

Key properties:
- one executor per run at a time (PostgreSQL advisory lock on a dedicated
  connection);
- raw model answers are stored immediately by the engine callback, so after a
  crash the same stage is replayed from those answers instead of paying twice;
- every accepted stage stores a RECOVERY_CONTEXT snapshot and the next stage is
  only started when its dependencies (and, in manual mode, the approval) allow
  it.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from sqlalchemy import select

from backend.workflow_capabilities import CAPABILITY_CACHE
from backend.workflow_context import (
    TokenBudgetConfig,
    TokenCounter,
    resolve_token_counter,
)
from backend.workflow_definitions import STAGES
from backend.workflow_knowledge import KnowledgeMode, RetrievalSnapshot
from backend.workflow_engine import (
    LLMProvider,
    ProviderCompletion,
    SubstageEvent,
    WorkflowUsageCollector,
    execute_stage,
)
from backend.workflow_models import (
    StageId,
    StageResult,
    ValidationOutcome,
)

from ..config import get_settings
from ..db import mapping
from ..db.fencing import current_fence, execution_fence
from ..db.models import WorkflowRun, WorkflowStageExecution
from ..db.repositories import (
    events,
    llm,
    recovery,
    results,
    retrieval_snapshots,
    runs,
    substages,
)
from ..db.session import session_scope
from .knowledge_retrieval import retrieve as retrieve_knowledge
from .run_locks import (
    RunBusy,
    acquire_run_command,
)

logger = logging.getLogger(__name__)


class RunStateError(RuntimeError):
    """The run cannot be executed in its current state."""


@dataclass(frozen=True)
class ExecutionSummary:
    run_id: uuid.UUID
    project_id: uuid.UUID
    status: str
    completed_stages: int
    failed_stage_key: str | None = None
    paused_for: str | None = None
    error: str | None = None


class _ReplayProvider:
    """Returns previously received answers before calling the real provider."""

    provider_name = "replay"

    def __init__(self, inner: LLMProvider, responses: list[str]) -> None:
        self.inner = inner
        self.responses = list(responses)
        self.replayed = 0
        self.model = getattr(inner, "model", None)

    def _pop(self) -> str | None:
        if not self.responses:
            return None
        self.replayed += 1
        return self.responses.pop(0)

    def complete(self, system_prompt: str, user_prompt: str, *, max_tokens: int) -> str:
        stored = self._pop()
        if stored is not None:
            return stored
        return self.inner.complete(system_prompt, user_prompt, max_tokens=max_tokens)

    def complete_with_usage(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        stage_id: str,
        substage: str,
        attempt_number: int,
        estimated_input_tokens: int,
        token_count_method: str,
    ) -> ProviderCompletion:
        stored = self._pop()
        if stored is not None:
            return ProviderCompletion(
                content=stored,
                model_identifier=self.model,
                response_status="completed",
            )
        inner = getattr(self.inner, "complete_with_usage", None)
        if callable(inner):
            return inner(
                system_prompt,
                user_prompt,
                max_tokens=max_tokens,
                stage_id=stage_id,
                substage=substage,
                attempt_number=attempt_number,
                estimated_input_tokens=estimated_input_tokens,
                token_count_method=token_count_method,
            )
        return ProviderCompletion(
            content=self.inner.complete(
                system_prompt, user_prompt, max_tokens=max_tokens
            ),
            model_identifier=self.model,
            response_status="completed",
        )


def _provider_identity(provider: LLMProvider) -> tuple[str, str]:
    settings = get_settings()
    identifier = getattr(provider, "model", None) or settings.llm_model
    name = getattr(provider, "provider_name", None) or "openai"
    return name, identifier


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WorkflowExecutor:
    def __init__(
        self,
        provider: LLMProvider,
        *,
        token_budget: TokenBudgetConfig | None = None,
        token_counter: TokenCounter | None = None,
        operation_id: uuid.UUID | None = None,
        execution_attempt: int = 1,
    ) -> None:
        self.provider = provider
        self.model_name = getattr(provider, "model", None)
        self.token_budget = token_budget or TokenBudgetConfig.from_environment(
            self.model_name
        )
        self.token_counter = token_counter or resolve_token_counter(self.model_name)
        self.provider_name, self.model_identifier = _provider_identity(provider)
        self.operation_id = operation_id
        self.execution_attempt = execution_attempt
        self._capabilities_loaded = False

    # -- public API ---------------------------------------------------------
    def run(self, run_id: uuid.UUID, *, run_lease=None) -> ExecutionSummary:
        if run_lease is not None:
            run_lease.assert_valid_for(run_id)
            self._ensure_capabilities()
            if current_fence() is not None:
                return self._run_locked(run_id)
            with execution_fence(run_lease):
                return self._run_locked(run_id)

        self._ensure_capabilities()
        command_lease = acquire_run_command(run_id)
        if command_lease is None:
            raise RunBusy(f"Run {run_id} is already being executed.")
        try:
            with execution_fence(command_lease):
                return self._run_locked(run_id)
        finally:
            command_lease.release()

    # -- internals ----------------------------------------------------------
    def _ensure_capabilities(self) -> None:
        if self._capabilities_loaded:
            return
        self._capabilities_loaded = True
        discover = getattr(self.provider, "discover_capabilities", None)
        if not callable(discover):
            return
        CAPABILITY_CACHE.ttl_seconds = self.token_budget.capability_cache_ttl_seconds
        try:
            capabilities = discover(
                timeout_seconds=self.token_budget.capability_discovery_timeout_seconds
            )
        except Exception as error:  # noqa: BLE001 - capability discovery is best effort
            logger.info(
                "Provider capability discovery failed for model=%s: %s",
                self.model_name,
                error,
            )
            return
        if capabilities is not None:
            self.token_budget = self.token_budget.with_discovered_capabilities(
                capabilities
            )

    def _run_locked(self, run_id: uuid.UUID) -> ExecutionSummary:
        self._ensure_capabilities()
        with session_scope() as session:
            run = runs.get_run(session, run_id)
            if run is None:
                raise RunStateError(f"Run {run_id} does not exist.")
            if run.status == "COMPLETED":
                stages = list(
                    session.scalars(
                        select_stages(run_id)
                    )
                )
                return ExecutionSummary(
                    run_id=run_id,
                    project_id=run.project_id,
                    status="COMPLETED",
                    completed_stages=sum(
                        1 for stage in stages if stage.status == "COMPLETED"
                    ),
                )
            if run.status == "CANCELLED":
                raise RunStateError(f"Run {run_id} was cancelled.")

            model = llm.get_or_create_model(
                session,
                provider=self.provider_name,
                identifier=self.model_identifier,
            )
            configuration = llm.get_or_create_default_configuration(session, model)
            model_id = model.id
            configuration_id = configuration.id
            project_id = run.project_id
            knowledge_mode = KnowledgeMode(run.knowledge_mode)
            was_pending = run.status == "PENDING"
            runs.set_run_status(
                session, run, "RUNNING", mark_started=True, error_message=None
            )
            run.pause_reason = None
            events.log_event(
                session,
                run_id=run_id,
                event_type=events.RUN_STARTED if was_pending else "RUN_RESUMED",
                metadata=(
                    {"operation_id": str(self.operation_id)}
                    if self.operation_id
                    else {}
                ),
            )
            state = recovery.load_run_state(session, run)

        for index, stage_definition in enumerate(STAGES):
            key = mapping.stage_key(stage_definition.id)
            with session_scope() as session:
                run = runs.get_run(session, run_id)
                if run is None:
                    raise RunStateError(f"Run {run_id} disappeared.")
                if run.status == "CANCELLED":
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="RUN_CANCELLED",
                        description="Cancelled before the next stage.",
                    )
                    return ExecutionSummary(
                        run_id=run_id,
                        project_id=project_id,
                        status="CANCELLED",
                        completed_stages=len(state.completed_stages),
                    )

                stage = runs.get_stage_execution(session, run_id, key)
                if stage is None:
                    raise RunStateError(f"Stage execution {key} is missing.")
                if stage.status == "COMPLETED":
                    if stage_definition.id not in state.results_by_id:
                        state = recovery.load_run_state(session, run)
                    continue

                if stage.status == "INVALIDATED":
                    events.log_event(
                        session,
                        run_id=run_id,
                        stage_execution_id=stage.id,
                        event_type="STAGE_RESET",
                        description=stage.invalidation_reason,
                    )
                    self._reset_stage(session, run, stage, bump_revision=False)
                elif stage.status == "FAILED":
                    self._reset_stage(session, run, stage, bump_revision=True)
                elif stage.status == "RUNNING":
                    # Interrupted run: keep the revision so stored raw answers
                    # can be replayed instead of calling the model again.
                    stage.status = "PENDING"
                    stage.started_at = None
                    stage.completed_at = None
                    stage.updated_at = _now()

                if index > 0 and run.approval_mode == "MANUAL":
                    previous_key = mapping.stage_key(STAGES[index - 1].id)
                    previous = runs.get_stage_execution(
                        session, run_id, previous_key
                    )
                    if previous is not None and previous.status == "COMPLETED":
                        if previous.approval_status == "PENDING":
                            return self._pause_for_review(
                                session,
                                run,
                                run_id,
                                project_id,
                                len(state.completed_stages),
                                previous_key,
                                "approval_required",
                            )
                        if previous.approval_status == "REJECTED":
                            runs.set_run_status(
                                session, run, "PAUSED", mark_completed=False
                            )
                            run.pause_reason = "previous_stage_rejected"
                            events.log_event(
                                session,
                                run_id=run_id,
                                stage_execution_id=previous.id,
                                event_type="RUN_PAUSED",
                                description="Previous stage was rejected.",
                            )
                            return ExecutionSummary(
                                run_id=run_id,
                                project_id=project_id,
                                status="PAUSED",
                                completed_stages=len(state.completed_stages),
                                paused_for=previous_key,
                                error="The previous stage was rejected.",
                            )

                missing = [
                    dependency
                    for dependency in stage_definition.dependencies
                    if dependency not in state.results_by_id
                ]
                if missing:
                    raise RunStateError(
                        f"Stage {key} is missing dependencies: "
                        + ", ".join(item.value for item in missing)
                    )

                runs.set_stage_status(session, stage, "RUNNING", mark_started=True)
                stage.execution_revision = stage.execution_revision or 1
                stage.approval_status = "NOT_REQUIRED"
                stage.approved_version_id = None
                stage.approved_by = None
                stage.approved_at = None
                stage.approval_comment = None
                stage.invalidated_at = None
                stage.invalidation_reason = None
                runs.touch_heartbeat(session, run)
                events.log_event(
                    session,
                    run_id=run_id,
                    stage_execution_id=stage.id,
                    event_type=events.STAGE_STARTED,
                    description=key,
                    metadata={
                        "revision": stage.execution_revision,
                        **(
                            {"operation_id": str(self.operation_id)}
                            if self.operation_id
                            else {}
                        ),
                    },
                )
                stage_execution_id = stage.id

            raw_responses: list[str] = []
            with session_scope() as session:
                stage = session.get(WorkflowStageExecution, stage_execution_id)
                raw_responses = substages.stored_raw_responses(
                    session,
                    stage_execution=stage,
                    revision=stage.execution_revision,
                )
            provider = (
                _ReplayProvider(self.provider, raw_responses)
                if raw_responses
                else self.provider
            )
            usage = WorkflowUsageCollector(
                token_budget=self.token_budget,
                provider_name=self.provider_name,
            )

            def on_substage_event(event: SubstageEvent) -> None:
                if self.operation_id is not None and event.operation_id is None:
                    event = replace(event, operation_id=self.operation_id)
                with session_scope() as event_session:
                    event_run = runs.get_run(event_session, run_id)
                    event_stage = event_session.get(
                        WorkflowStageExecution, stage_execution_id
                    )
                    if event_run is None or event_stage is None:
                        raise RunStateError(
                            "The run or stage disappeared during execution."
                        )
                    substages.apply_event(
                        event_session,
                        run_id=run_id,
                        stage_execution=event_stage,
                        event=event,
                        model_id=model_id,
                        configuration_id=configuration_id,
                        operation_id=self.operation_id,
                        execution_attempt=self.execution_attempt,
                    )
                    runs.touch_heartbeat(event_session, event_run)

            knowledge = self._knowledge_snapshot(
                run_id, key, stage_definition, knowledge_mode, state
            )
            outcome = execute_stage(
                provider,
                stage_definition,
                state.project_description,
                source_ledger=state.source_ledger,
                caveat_ledger=state.caveat_ledger,
                dependency_results=state.results_by_id,
                token_budget=self.token_budget,
                token_counter=self.token_counter,
                usage=usage,
                model_name=self.model_name,
                on_substage_event=on_substage_event,
                knowledge=knowledge,
            )

            with session_scope() as session:
                run = runs.get_run(session, run_id)
                if run is None:
                    raise RunStateError(f"Run {run_id} disappeared.")
                stage = session.get(WorkflowStageExecution, stage_execution_id)
                if stage is None:
                    raise RunStateError("The stage execution disappeared.")

                if outcome.error is not None:
                    self._persist_partial(session, stage, outcome)
                    runs.set_stage_status(session, stage, "FAILED", mark_completed=True)
                    stage.approval_status = "REJECTED"
                    runs.set_run_status(
                        session,
                        run,
                        "FAILED",
                        mark_completed=True,
                        error_message=outcome.error.description,
                    )
                    run.pause_reason = None
                    events.log_event(
                        session,
                        run_id=run_id,
                        stage_execution_id=stage.id,
                        event_type=events.STAGE_FAILED,
                        description=outcome.error.description,
                        metadata={"substage": outcome.error.substage},
                    )
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type=events.RUN_FAILED,
                        description=outcome.error.description,
                    )
                    return ExecutionSummary(
                        run_id=run_id,
                        project_id=project_id,
                        status="FAILED",
                        completed_stages=len(state.completed_stages),
                        failed_stage_key=key,
                        error=outcome.error.description,
                    )

                stage_result: StageResult = outcome.stage_result  # type: ignore[assignment]
                saved_version = results.save_stage_result(
                    session,
                    stage_execution=stage,
                    stage_result=stage_result,
                    source_operation_id=self.operation_id,
                )
                events.log_event(
                    session,
                    run_id=run_id,
                    stage_execution_id=stage.id,
                    event_type=events.RESULT_PERSISTED,
                    description=key,
                    metadata={
                        "revision": stage.execution_revision,
                        "version": saved_version.version,
                        "execution_attempt": self.execution_attempt,
                        **(
                            {"operation_id": str(self.operation_id)}
                            if self.operation_id
                            else {}
                        ),
                    },
                )
                recovery.save_recovery_context(
                    session,
                    stage_execution=stage,
                    stage_result=stage_result,
                    source_ledger=outcome.source_ledger,
                    caveat_ledger=outcome.caveat_ledger,
                )
                validation_outcome = stage_result.validation_outcome
                runs.set_stage_status(
                    session,
                    stage,
                    mapping.stage_status(validation_outcome),
                    mark_completed=True,
                )
                stage.approval_status = mapping.approval_status(
                    validation_outcome, approval_mode=run.approval_mode
                )
                events.log_event(
                    session,
                    run_id=run_id,
                    stage_execution_id=stage.id,
                    event_type=events.STAGE_COMPLETED,
                    description=key,
                    metadata={
                        "validation_outcome": validation_outcome.value,
                        "revision": stage.execution_revision,
                    },
                )
                runs.touch_heartbeat(session, run)

                if validation_outcome is ValidationOutcome.FAILED:
                    runs.set_run_status(
                        session,
                        run,
                        "FAILED",
                        mark_completed=True,
                        error_message="Validation found blocking issues.",
                    )
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type=events.RUN_FAILED,
                        description="Validation found blocking issues.",
                    )
                    return ExecutionSummary(
                        run_id=run_id,
                        project_id=project_id,
                        status="FAILED",
                        completed_stages=len(state.completed_stages),
                        failed_stage_key=key,
                        error="Validation found blocking issues.",
                    )

                state.results_by_id[stage_definition.id] = stage_result
                state.completed_stages.append(stage_result)
                state.source_ledger = outcome.source_ledger
                state.caveat_ledger = outcome.caveat_ledger

                if validation_outcome is ValidationOutcome.NEEDS_REVIEW:
                    return self._pause_for_review(
                        session,
                        run,
                        run_id,
                        project_id,
                        len(state.completed_stages),
                        key,
                        "validation_review",
                    )

                if run.approval_mode == "MANUAL":
                    return self._pause_for_review(
                        session,
                        run,
                        run_id,
                        project_id,
                        len(state.completed_stages),
                        key,
                        "approval_required",
                    )

        with session_scope() as session:
            run = runs.get_run(session, run_id)
            if run is None:
                raise RunStateError(f"Run {run_id} disappeared.")
            runs.set_run_status(session, run, "COMPLETED", mark_completed=True)
            run.pause_reason = None
            events.log_event(
                session,
                run_id=run_id,
                event_type=events.RUN_COMPLETED,
                metadata={"stages": len(STAGES)},
            )
            return ExecutionSummary(
                run_id=run_id,
                project_id=project_id,
                status="COMPLETED",
                completed_stages=len(state.completed_stages),
            )

    # -- helpers ------------------------------------------------------------
    def _knowledge_snapshot(
        self,
        run_id: uuid.UUID,
        stage_key: str,
        stage_definition,
        knowledge_mode: KnowledgeMode,
        state,
    ) -> RetrievalSnapshot | None:
        """The stored Knowledge Base context of Technology Selection, if any.

        Baseline runs never reach the catalog.  Otherwise the active snapshot is
        reused (regeneration, recovery, replay); it is built and stored only the
        first time, from the approved Project Analysis result.
        """
        if (
            knowledge_mode is KnowledgeMode.BASELINE
            or stage_definition.id is not StageId.TECHNOLOGY_SELECTION
        ):
            return None
        with session_scope() as session:
            record = retrieval_snapshots.get_active(session, run_id, stage_key)
            if record is not None:
                return retrieval_snapshots.to_snapshot(record)
            analysis = state.results_by_id[StageId.PROJECT_ANALYSIS].generated_result
            snapshot = retrieve_knowledge(
                session, knowledge_mode, analysis, state.project_description
            )
            record = retrieval_snapshots.save(session, run_id, stage_key, snapshot)
            events.log_event(
                session,
                run_id=run_id,
                event_type="KNOWLEDGE_SNAPSHOT_SAVED",
                description=stage_key,
                metadata={
                    "snapshot_id": str(record.id),
                    "mode": snapshot.mode.value,
                    "content_sha256": snapshot.content_sha256,
                    "entries": len(snapshot.entries),
                    "coverage_gaps": len(snapshot.coverage_gaps),
                },
            )
            return snapshot

    def _reset_stage(
        self,
        session,
        run: WorkflowRun,
        stage: WorkflowStageExecution,
        *,
        bump_revision: bool,
    ) -> None:
        if bump_revision:
            stage.execution_revision = (stage.execution_revision or 1) + 1
            recovery.supersede_recovery_context(
                session, run_id=run.id, stage_keys=[stage.stage_key]
            )
        stage.status = "PENDING"
        stage.approval_status = "NOT_REQUIRED"
        stage.approved_version_id = None
        stage.approved_by = None
        stage.approved_at = None
        stage.approval_comment = None
        stage.invalidated_at = None
        stage.invalidation_reason = None
        stage.started_at = None
        stage.completed_at = None
        stage.updated_at = _now()

    def _pause_for_review(
        self,
        session,
        run: WorkflowRun,
        run_id: uuid.UUID,
        project_id: uuid.UUID,
        completed_stages: int,
        stage_key_value: str,
        reason: str,
    ) -> ExecutionSummary:
        runs.set_run_status(session, run, "NEEDS_REVIEW", mark_completed=False)
        run.pause_reason = reason
        events.log_event(
            session,
            run_id=run_id,
            event_type="RUN_PAUSED",
            description=reason,
            metadata={"stage": stage_key_value},
        )
        return ExecutionSummary(
            run_id=run_id,
            project_id=project_id,
            status="NEEDS_REVIEW",
            completed_stages=completed_stages,
            paused_for=stage_key_value,
        )

    def _persist_partial(self, session, stage, outcome) -> None:
        if outcome.analysis is not None:
            analysis_row = substages.latest_substage(
                session, stage_execution=stage, substage="analysis"
            )
            if analysis_row is not None:
                results.add_artifact(
                    session,
                    stage_execution=stage,
                    substage_execution_id=analysis_row.id,
                    artifact_type=mapping.ARTIFACT_ANALYSIS,
                    content=outcome.analysis.model_dump(mode="json"),
                )
        if outcome.generated_result is not None:
            generation_row = substages.latest_substage(
                session, stage_execution=stage, substage="generation"
            )
            if generation_row is not None:
                results.add_artifact(
                    session,
                    stage_execution=stage,
                    substage_execution_id=generation_row.id,
                    artifact_type=mapping.ARTIFACT_GENERATION,
                    content=outcome.generated_result.model_dump(mode="json"),
                )


def select_stages(run_id: uuid.UUID):
    return (
        select(WorkflowStageExecution)
        .where(WorkflowStageExecution.workflow_run_id == run_id)
        .order_by(WorkflowStageExecution.execution_order)
    )
