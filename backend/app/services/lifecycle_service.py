"""Manual approval, rejection, result editing and downstream invalidation."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.workflow_context import TokenBudgetConfig, resolve_token_counter
from backend.workflow_definitions import STAGES
from backend.workflow_engine import (
    LLMProvider,
    WorkflowUsageCollector,
    determine_validation_outcome,
    revalidate_generated_result,
)
from backend.workflow_models import (
    ExecutionMetadata,
    PreliminaryReview,
    StageAnalysis,
    StageId,
    StageResult,
    ValidationOutcome,
)

from ..db import mapping
from ..db.fencing import current_fence
from ..db.models import (
    StageResultVersion,
    WorkflowRun,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from ..db.repositories import (
    events,
    llm,
    projects,
    recovery,
    results,
    retrieval_snapshots,
    runs,
    substages,
)
from ..db.repositories.projects import DEMO_EMAIL
from ..db.session import session_scope
from .operation_execution import enqueue_operation, execute_operation_sync
from .run_locks import run_command_scope
from .run_service import RunOutcome, resume_run
from .workflow_executor import _provider_identity


def _stage_definition(stage_id: StageId):
    return next(stage for stage in STAGES if stage.id is stage_id)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lock_stage(
    session: Session, run_id: uuid.UUID, stage_key_value: str
) -> tuple[WorkflowRun, WorkflowStageExecution]:
    run = runs.get_run(session, run_id)
    if run is None:
        raise ValueError(f"Run {run_id} does not exist.")
    stage = session.scalar(
        select(WorkflowStageExecution)
        .where(
            WorkflowStageExecution.workflow_run_id == run_id,
            WorkflowStageExecution.stage_key == stage_key_value,
        )
        .with_for_update()
    )
    if stage is None:
        raise ValueError(f"Stage {stage_key_value} does not exist in this run.")
    return run, stage


def approve_stage(
    run_id: uuid.UUID,
    stage_key_value: str,
    *,
    comment: str | None = None,
    user_email: str = DEMO_EMAIL,
) -> None:
    """Record an approval decision; execution continues only on explicit resume."""
    mapping.stage_id(stage_key_value)
    with run_command_scope(run_id):
        with session_scope() as session:
            _run, stage = _lock_stage(session, run_id, stage_key_value)
            if stage.status != "COMPLETED":
                raise ValueError("Only completed stages can be approved.")
            if stage.approval_status == "APPROVED":
                raise ValueError("This stage has already been approved.")
            if stage.approval_status != "PENDING":
                raise ValueError("This stage is not awaiting approval.")
            version = results.current_version(session, stage)
            if version is None:
                raise ValueError("The stage has no current result version.")

            user = projects.get_or_create_user(session, email=user_email)
            stage.approval_status = "APPROVED"
            stage.approved_version_id = version.id
            stage.approved_by = user.id
            stage.approved_at = _now()
            stage.approval_comment = comment
            events.log_event(
                session,
                run_id=run_id,
                stage_execution_id=stage.id,
                event_type="STAGE_APPROVED",
                description=comment,
                metadata={"version": version.version},
            )


def reject_stage(
    run_id: uuid.UUID,
    stage_key_value: str,
    *,
    comment: str,
    user_email: str = DEMO_EMAIL,
) -> None:
    """Reject a stage result; the run is paused until it is fixed/regenerated."""
    if not comment or not comment.strip():
        raise ValueError("A rejection comment is required.")
    mapping.stage_id(stage_key_value)
    with run_command_scope(run_id):
        with session_scope() as session:
            run, stage = _lock_stage(session, run_id, stage_key_value)
            if stage.status != "COMPLETED":
                raise ValueError("Only completed stages can be rejected.")
            if stage.approval_status == "REJECTED":
                raise ValueError("This stage has already been rejected.")
            if stage.approval_status not in {"PENDING", "APPROVED"}:
                raise ValueError("This stage has no approval decision to reject.")
            user = projects.get_or_create_user(session, email=user_email)
            stage.approval_status = "REJECTED"
            stage.approved_version_id = None
            stage.approved_by = None
            stage.approved_at = None
            stage.approval_comment = comment
            runs.set_run_status(session, run, "PAUSED", mark_completed=False)
            run.pause_reason = "stage_rejected"
            events.log_event(
                session,
                run_id=run_id,
                stage_execution_id=stage.id,
                event_type="STAGE_REJECTED",
                description=comment,
                metadata={"user": str(user.id)},
            )


def invalidate_downstream(
    session: Session,
    *,
    run: WorkflowRun,
    stage: WorkflowStageExecution,
    reason: str,
) -> list[str]:
    """Mark every later stage as invalidated and supersede its snapshots."""
    downstream = list(
        session.scalars(
            select(WorkflowStageExecution)
            .where(
                WorkflowStageExecution.workflow_run_id == run.id,
                WorkflowStageExecution.execution_order > stage.execution_order,
            )
            .order_by(WorkflowStageExecution.execution_order)
        )
    )
    invalidated: list[str] = []
    for later in downstream:
        if later.status in {"COMPLETED", "FAILED", "RUNNING"}:
            later.status = "INVALIDATED"
            later.invalidated_at = _now()
            later.invalidation_reason = reason
            later.approval_status = "NOT_REQUIRED"
            later.approved_version_id = None
            later.approved_by = None
            later.approved_at = None
            later.approval_comment = None
            later.execution_revision = (later.execution_revision or 1) + 1
            invalidated.append(later.stage_key)
            events.log_event(
                session,
                run_id=run.id,
                stage_execution_id=later.id,
                event_type="STAGE_INVALIDATED",
                description=reason,
                metadata={"revision": later.execution_revision},
            )
    if invalidated:
        recovery.supersede_recovery_context(
            session, run_id=run.id, stage_keys=invalidated
        )
        # The retrieval for a stage depends on the earlier results that just
        # changed; the next execution builds a fresh snapshot, history stays.
        retrieval_snapshots.supersede(session, run_id=run.id, stage_keys=invalidated)
    return invalidated


def edit_stage_result(
    run_id: uuid.UUID,
    stage_key_value: str,
    payload: dict,
    *,
    provider: LLMProvider,
    comment: str | None = None,
    user_email: str = DEMO_EMAIL,
    token_budget: TokenBudgetConfig | None = None,
    token_counter=None,
    operation_id: uuid.UUID | None = None,
    execution_attempt: int = 1,
) -> StageResult:
    """Append a user version, re-validate it and invalidate downstream stages."""
    if current_fence() is None:
        mapping.stage_id(stage_key_value)
        new_operation_id = operation_id or uuid.uuid4()
        with session_scope() as session:
            run = runs.get_run(session, run_id)
            stage = session.scalar(
                select(WorkflowStageExecution).where(
                    WorkflowStageExecution.workflow_run_id == run_id,
                    WorkflowStageExecution.stage_key == stage_key_value,
                )
            )
            if run is None or stage is None:
                raise ValueError(f"Run/stage {run_id}/{stage_key_value} not found.")
            baseline = {
                "run_status": run.status,
                "pause_reason": run.pause_reason,
                "stage_revision": stage.execution_revision,
            }
            expected_revision = stage.execution_revision + 1
        enqueue_operation(
            run_id=run_id,
            operation_type="EDIT_STAGE",
            operation_id=new_operation_id,
            request_key=f"edit:{run_id}:{stage_key_value}:{new_operation_id}",
            request_hash="direct-edit",
            stage_key=stage_key_value,
            expected_revision=expected_revision,
            baseline_state=baseline,
            payload={"payload": payload, "comment": comment},
            log_queued=False,
        )

        def action(lease):
            return edit_stage_result(
                run_id,
                stage_key_value,
                payload,
                provider=provider,
                comment=comment,
                user_email=user_email,
                token_budget=token_budget,
                token_counter=token_counter,
                operation_id=new_operation_id,
                execution_attempt=lease.execution_attempt or 1,
            )

        return execute_operation_sync(new_operation_id, run_id, action)

    stage_id = mapping.stage_id(stage_key_value)
    stage_definition = _stage_definition(stage_id)
    output_model = results.OUTPUT_MODEL_BY_STAGE[stage_id]
    generated = output_model.model_validate(payload)

    with session_scope() as session:
        run = runs.get_run(session, run_id)
        if run is None:
            raise ValueError(f"Run {run_id} does not exist.")
        stage = session.scalar(
            select(WorkflowStageExecution).where(
                WorkflowStageExecution.workflow_run_id == run_id,
                WorkflowStageExecution.stage_key == stage_key_value,
            )
        )
        if stage is None:
            raise ValueError(f"Stage {stage_key_value} does not exist in this run.")
        if stage.status != "COMPLETED":
            raise ValueError("Only completed stages can be edited.")
        state = recovery.load_run_state(session, run)
        current_version = results.current_version(session, stage)
        if current_version is None:
            raise ValueError("The stage has no stored result to edit.")
        analysis = StageAnalysis.model_validate(current_version.content["analysis"])
        description = state.project_description
        prior_results = [
            result
            for result in state.completed_stages
            if result.stage_id is not stage_id
        ]
        source_ledger, caveat_ledger = recovery.rebuild_ledgers(
            description, prior_results
        )
        dependency_results = {
            result.stage_id: result
            for result in prior_results
            if result.stage_id in stage_definition.dependencies
        }
        provider_name, model_identifier = _provider_identity(provider)
        model = llm.get_or_create_model(
            session, provider=provider_name, identifier=model_identifier
        )
        configuration = llm.get_or_create_default_configuration(session, model)
        stage_execution_id = stage.id
        expected_revision = stage.execution_revision
        revision = expected_revision + 1
        model_id = model.id
        configuration_id = configuration.id

    budget = token_budget or TokenBudgetConfig.from_environment(
        getattr(provider, "model", None)
    )
    counter = token_counter or resolve_token_counter(getattr(provider, "model", None))
    usage = WorkflowUsageCollector(
        token_budget=budget, provider_name=provider_name
    )

    def on_substage_event(event) -> None:
        if operation_id is not None and event.operation_id is None:
            event = replace(event, operation_id=operation_id)
        with session_scope() as event_session:
            event_stage = event_session.get(
                WorkflowStageExecution, stage_execution_id
            )
            if event_stage is None:
                raise RuntimeError("The stage disappeared during re-validation.")
            substages.apply_event(
                event_session,
                run_id=run_id,
                stage_execution=event_stage,
                event=event,
                model_id=model_id,
                configuration_id=configuration_id,
                operation_id=operation_id,
                execution_attempt=execution_attempt,
                revision=revision,
                isolate_operation=True,
            )

    with session_scope() as session:
        record = retrieval_snapshots.get_active(session, run_id, stage_key_value)
        knowledge = retrieval_snapshots.to_snapshot(record) if record else None
    review = revalidate_generated_result(
        provider,
        stage_definition,
        analysis=analysis,
        generated_result=generated,
        source_ledger=source_ledger,
        caveat_ledger=caveat_ledger,
        dependency_results=dependency_results,
        token_budget=budget,
        token_counter=counter,
        usage=usage,
        model_name=getattr(provider, "model", None),
        on_substage_event=on_substage_event,
        knowledge=knowledge,
    )
    outcome = determine_validation_outcome(stage_definition, review)

    with session_scope() as session:
        run, stage = _lock_stage(session, run_id, stage_key_value)
        existing = None
        if operation_id is not None:
            existing = session.scalar(
                select(StageResultVersion).where(
                    StageResultVersion.stage_execution_id == stage.id,
                    StageResultVersion.source_operation_id == operation_id,
                )
            )
        if existing is not None and stage.execution_revision >= revision:
            return _stored_edited_result(
                session,
                stage=stage,
                version=existing,
                output_model=output_model,
                stage_definition=stage_definition,
            )
        if stage.execution_revision != expected_revision:
            raise ValueError(
                "The stage revision changed before the edit committed; "
                "the operation is stale."
            )
        if stage.status != "COMPLETED":
            raise ValueError("Only completed stages can be edited.")

        user = projects.get_or_create_user(session, email=user_email)
        version = results.save_user_version(
            session,
            stage_execution=stage,
            generated_result=generated,
            user_id=user.id,
            comment=comment or "User edit",
            input_versions={
                "dependencies": [
                    dependency.value
                    for dependency in stage_definition.dependencies
                ]
            },
            source_operation_id=operation_id,
        )
        stage.execution_revision = revision
        recovery.supersede_recovery_context(
            session, run_id=run_id, stage_keys=[stage_key_value]
        )
        invalidated = invalidate_downstream(
            session,
            run=run,
            stage=stage,
            reason=f"Upstream result edited at {stage_key_value}",
        )
        events.log_event(
            session,
            run_id=run_id,
            stage_execution_id=stage.id,
            event_type="RESULT_EDITED",
            description=comment,
            metadata={
                "version": version.version,
                "revision": revision,
                "execution_attempt": execution_attempt,
                "invalidated": invalidated,
                **(
                    {"operation_id": str(operation_id)}
                    if operation_id
                    else {}
                ),
            },
        )

        validation_row = substages.latest_substage(
            session,
            stage_execution=stage,
            substage="validation",
            revision=revision,
        )
        if validation_row is None:
            raise RuntimeError("The re-validation substage was not persisted.")
        results.store_validation_review(
            session,
            stage_execution=stage,
            validation_substage=validation_row,
            review=review,
        )

        edited_result = _build_edited_result(
            stage_definition=stage_definition,
            stage_execution=stage,
            version=version,
            generated=generated,
            analysis=analysis,
            review=review,
            outcome=outcome,
        )

        if outcome is ValidationOutcome.FAILED:
            stage.status = "FAILED"
            stage.approval_status = "REJECTED"
            stage.completed_at = _now()
            runs.set_run_status(
                session,
                run,
                "FAILED",
                mark_completed=True,
                error_message="Re-validation of the edited result found blocking issues.",
            )
            run.pause_reason = None
            events.log_event(
                session,
                run_id=run_id,
                stage_execution_id=stage.id,
                event_type=events.RUN_FAILED,
                description="Edited result failed re-validation.",
                metadata={
                    "revision": revision,
                    "execution_attempt": execution_attempt,
                    **(
                        {"operation_id": str(operation_id)}
                        if operation_id
                        else {}
                    ),
                },
            )
            events.log_event(
                session,
                run_id=run_id,
                stage_execution_id=stage.id,
                event_type=events.RESULT_PERSISTED,
                description="edited_result_failed",
                metadata={
                    "revision": revision,
                    "execution_attempt": execution_attempt,
                    "outcome": "failed",
                    **(
                        {"operation_id": str(operation_id)}
                        if operation_id
                        else {}
                    ),
                },
            )
            return edited_result

        stage.status = "COMPLETED"
        stage.approval_status = mapping.approval_status(
            outcome, approval_mode=run.approval_mode
        )
        stage.completed_at = stage.completed_at or _now()

        all_results = prior_results + [edited_result]
        all_results.sort(key=lambda result: results.stage_ids_in_order().index(result.stage_id))
        source_ledger_after, caveat_ledger_after = recovery.rebuild_ledgers(
            description, all_results
        )
        recovery.save_recovery_context(
            session,
            stage_execution=stage,
            stage_result=edited_result,
            source_ledger=source_ledger_after,
            caveat_ledger=caveat_ledger_after,
        )

        if run.approval_mode == "MANUAL":
            runs.set_run_status(session, run, "NEEDS_REVIEW", mark_completed=False)
            run.pause_reason = "approval_required"
        else:
            runs.set_run_status(session, run, "PAUSED", mark_completed=False)
            run.pause_reason = "result_edited"
        events.log_event(
            session,
            run_id=run_id,
            stage_execution_id=stage.id,
            event_type="RESULT_REVALIDATED",
            description=outcome.value,
            metadata={
                "revision": revision,
                "execution_attempt": execution_attempt,
                **(
                    {"operation_id": str(operation_id)}
                    if operation_id
                    else {}
                ),
            },
        )
        events.log_event(
            session,
            run_id=run_id,
            stage_execution_id=stage.id,
            event_type=events.RESULT_PERSISTED,
            description="edited_result",
            metadata={
                "revision": revision,
                "version": version.version,
                "execution_attempt": execution_attempt,
                "outcome": outcome.value,
                **(
                    {"operation_id": str(operation_id)}
                    if operation_id
                    else {}
                ),
            },
        )
        return edited_result


def _stored_edited_result(
    session,
    *,
    stage: WorkflowStageExecution,
    version: StageResultVersion,
    output_model,
    stage_definition,
) -> StageResult:
    analysis = StageAnalysis.model_validate(version.content["analysis"])
    generated = output_model.model_validate(version.content["generated_result"])
    artifact = results.latest_validation_artifact(
        session,
        stage_execution_id=stage.id,
        revision=stage.execution_revision,
    )
    if artifact is None:
        raise RuntimeError("The stored edited validation output is missing.")
    review = PreliminaryReview.model_validate(artifact.content)
    outcome = determine_validation_outcome(stage_definition, review)
    return _build_edited_result(
        stage_definition=stage_definition,
        stage_execution=stage,
        version=version,
        generated=generated,
        analysis=analysis,
        review=review,
        outcome=outcome,
    )


def _build_edited_result(
    *,
    stage_definition,
    stage_execution: WorkflowStageExecution,
    version,
    generated,
    analysis: StageAnalysis,
    review,
    outcome: ValidationOutcome,
) -> StageResult:
    from backend.workflow_models import (
        ExecutionMetadata,
        SubstageExecution,
        WorkflowStatus,
    )

    status = (
        WorkflowStatus.COMPLETED
        if outcome is ValidationOutcome.PASSED
        else WorkflowStatus.FAILED
    )
    payload = {
        "stage_id": stage_execution.stage_key.lower(),
        "stage_name": stage_definition.name,
        "status": status.value,
        "validation_outcome": outcome.value,
        "version": version.version,
        "created_at": version.created_at.isoformat(),
        "updated_at": _now().isoformat(),
        "input_summary": version.content.get("input_summary") or "user edit",
        "analysis": analysis.model_dump(mode="json"),
        "generated_result": generated.model_dump(mode="json"),
        "validation": review.model_dump(mode="json"),
        "assumptions": list(version.assumptions or []),
        "warnings": list(
            dict.fromkeys(review.warnings + review.unresolved_warnings)
        ),
        "errors": [],
        "execution_metadata": ExecutionMetadata(
            provider="user-edit",
            substages=[
                SubstageExecution(name=name, duration_seconds=0.0, attempts=[])
                for name in ("analysis", "generation", "validation")
            ],
        ).model_dump(mode="json"),
    }
    return recovery.validate_stage_result_dump(payload)


def regenerate_stage(
    run_id: uuid.UUID,
    stage_key_value: str,
    *,
    provider: LLMProvider | None = None,
    operation_id: uuid.UUID | None = None,
    run_lease=None,
    execution_attempt: int = 1,
) -> RunOutcome | None:
    """Reset a rejected/failed stage and optionally resume execution."""
    if run_lease is None and current_fence() is None:
        mapping.stage_id(stage_key_value)
        new_operation_id = operation_id or uuid.uuid4()
        with session_scope() as session:
            run = runs.get_run(session, run_id)
            stage = session.scalar(
                select(WorkflowStageExecution).where(
                    WorkflowStageExecution.workflow_run_id == run_id,
                    WorkflowStageExecution.stage_key == stage_key_value,
                )
            )
            if run is None or stage is None:
                raise ValueError(f"Run/stage {run_id}/{stage_key_value} not found.")
            baseline = {
                "run_status": run.status,
                "pause_reason": run.pause_reason,
                "stage_revision": stage.execution_revision,
                "stage_status": stage.status,
                "approval_status": stage.approval_status,
            }
            expected_revision = stage.execution_revision + 1
        enqueue_operation(
            run_id=run_id,
            operation_type="REGENERATE_STAGE",
            operation_id=new_operation_id,
            request_key=f"regenerate:{run_id}:{stage_key_value}:{new_operation_id}",
            request_hash="direct-regenerate",
            stage_key=stage_key_value,
            expected_revision=expected_revision,
            baseline_state=baseline,
            log_queued=False,
        )

        def action(lease):
            return regenerate_stage(
                run_id,
                stage_key_value,
                provider=provider,
                operation_id=new_operation_id,
                run_lease=lease,
                execution_attempt=lease.execution_attempt or 1,
            )

        return execute_operation_sync(new_operation_id, run_id, action)

    mapping.stage_id(stage_key_value)
    with session_scope() as session:
        run, stage = _lock_stage(session, run_id, stage_key_value)
        if stage.approval_status != "REJECTED" and stage.status != "FAILED":
            raise ValueError(
                "Only a rejected or failed stage can be regenerated."
            )
        reason = stage.approval_comment or stage.invalidation_reason or "regeneration"
        invalidated = invalidate_downstream(
            session,
            run=run,
            stage=stage,
            reason=f"Upstream stage {stage_key_value} regenerated",
        )
        stage.execution_revision = (stage.execution_revision or 1) + 1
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
        recovery.supersede_recovery_context(
            session, run_id=run_id, stage_keys=[stage_key_value]
        )
        runs.set_run_status(session, run, "PAUSED", mark_completed=False)
        run.pause_reason = "regeneration_requested"
        events.log_event(
            session,
            run_id=run_id,
            stage_execution_id=stage.id,
            event_type="STAGE_REGENERATION_REQUESTED",
            description=reason,
            metadata={
                "invalidated": invalidated,
                **(
                    {"operation_id": str(operation_id)}
                    if operation_id
                    else {}
                ),
            },
        )

    if provider is None:
        return None
    return resume_run(
        run_id,
        provider,
        operation_id=operation_id,
        run_lease=run_lease,
        execution_attempt=execution_attempt,
    )
