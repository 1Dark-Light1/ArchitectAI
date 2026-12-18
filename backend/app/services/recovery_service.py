"""Run cancellation and crash recovery guarded by ownership leases."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from ..db.fencing import LeaseLost
from ..db.models import BackgroundOperation, WorkflowRun
from ..db.repositories import events, runs
from ..db.session import session_scope
from .run_locks import (
    RunBusy,
    command_scope,
    run_command_key,
    run_command_scope,
)

ACTIVE_STATUSES = ("PENDING", "RUNNING", "PAUSED", "NEEDS_REVIEW")
ACTIVE_OPERATION_STATUSES = ("QUEUED", "RUNNING", "RECOVERY_REQUIRED")


def cancel_run(run_id: uuid.UUID) -> None:
    """Cancel a run with priority over any in-flight worker.

    Lock order is operation rows -> run row, matching the worker fence.  The
    run generation is advanced and every active operation generation is
    advanced, so a worker that wakes up later cannot pass ownership checks.
    """
    with command_scope(run_command_key(run_id)):
        with session_scope() as session:
            active_operations = list(
                session.scalars(
                    select(BackgroundOperation)
                    .where(
                        BackgroundOperation.run_id == run_id,
                        BackgroundOperation.status.in_(ACTIVE_OPERATION_STATUSES),
                    )
                    .with_for_update()
                )
            )
            run = session.scalar(
                select(WorkflowRun)
                .where(WorkflowRun.id == run_id)
                .with_for_update()
            )
            if run is None:
                raise ValueError(f"Run {run_id} does not exist.")
            if run.status not in ACTIVE_STATUSES:
                raise ValueError(f"Run {run_id} is not active ({run.status}).")

            now = datetime.now(timezone.utc)
            for operation in active_operations:
                operation.status = "FAILED"
                operation.finished_at = now
                operation.last_error = "The run was cancelled by user request."
                operation.lock_generation = operation.lock_generation + 1
                operation.next_attempt_at = None
            runs.set_run_status(session, run, "CANCELLED", mark_completed=True)
            run.pause_reason = None
            run.run_lock_generation = run.run_lock_generation + 1
            events.log_event(
                session,
                run_id=run_id,
                event_type="RUN_CANCELLED",
                description="Cancelled by user request.",
                metadata={"operation_ids": [str(op.operation_id) for op in active_operations]},
            )


RUN_OPERATION_TYPES = ("START_RUN", "RESUME_RUN")


def recover_interrupted_runs(
    *,
    stale_after_seconds: int = 120,
    pause_reason: str = "interrupted_after_restart",
) -> list[uuid.UUID]:
    """Mark crashed RUNNING runs as PAUSED; never touches an actively locked run.

    A run with a RUNNING operation is skipped: the reconciler first decides that
    operation (succeeded or RECOVERY_REQUIRED). A RECOVERY_REQUIRED START/RESUME
    operation is closed here, so it stops occupying the run's active-operation
    slot and an explicit resume can replay the stored answers.
    """
    threshold = datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)
    with session_scope() as session:
        candidates = list(
            session.scalars(select(WorkflowRun).where(WorkflowRun.status == "RUNNING"))
        )
        stale_ids = [
            run.id
            for run in candidates
            if run.heartbeat_at is None or run.heartbeat_at < threshold
        ]

    recovered: list[uuid.UUID] = []
    for run_id in stale_ids:
        try:
            with run_command_scope(run_id):
                with session_scope() as session:
                    # Lock order: operation rows -> run row, as in cancel_run.
                    active_operations = list(
                        session.scalars(
                            select(BackgroundOperation)
                            .where(
                                BackgroundOperation.run_id == run_id,
                                BackgroundOperation.status.in_(
                                    ACTIVE_OPERATION_STATUSES
                                ),
                            )
                            .with_for_update()
                        )
                    )
                    run = session.scalar(
                        select(WorkflowRun)
                        .where(WorkflowRun.id == run_id)
                        .with_for_update()
                    )
                    if run is None or run.status != "RUNNING":
                        continue
                    if run.heartbeat_at is not None and run.heartbeat_at >= threshold:
                        continue
                    if any(op.status == "RUNNING" for op in active_operations):
                        continue
                    closed = [
                        op
                        for op in active_operations
                        if op.status == "RECOVERY_REQUIRED"
                        and op.operation_type in RUN_OPERATION_TYPES
                    ]
                    now = datetime.now(timezone.utc)
                    for operation in closed:
                        operation.status = "FAILED"
                        operation.finished_at = now
                        operation.next_attempt_at = None
                        operation.last_error = (
                            "Execution was interrupted; the run was paused for "
                            "an explicit resume."
                        )
                        # A worker that still holds the old generation can no
                        # longer pass ownership checks.
                        operation.lock_generation = operation.lock_generation + 1
                    runs.set_run_status(session, run, "PAUSED", mark_completed=False)
                    run.pause_reason = pause_reason
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="RUN_RECOVERED",
                        description="Run marked as interrupted.",
                        metadata={
                            "pause_reason": pause_reason,
                            "closed_operation_ids": [
                                str(op.operation_id) for op in closed
                            ],
                        },
                    )
                    recovered.append(run_id)
        except (RunBusy, LeaseLost):
            # An executor still owns the run, or it became terminal/rejected
            # ownership while we were looking at it.
            continue
    return recovered
