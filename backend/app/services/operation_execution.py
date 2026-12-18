"""Synchronous operation execution and ownership-protected command helpers."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from ..db.fencing import LeaseLost, execution_fence
from ..db.models import WorkflowRun
from ..db.repositories import events, operations
from ..db.repositories import runs as runs_repo
from ..db.session import session_scope
from .run_locks import (
    RunBusy,
    RunExecutionOwnershipError,
    acquire_operation_lease,
    acquire_run_execution,
    command_scope,
    run_command_key,
)


class OperationBusy(RuntimeError):
    """Another worker or command already owns the operation."""


def execute_operation_sync(
    operation_id: uuid.UUID,
    run_id: uuid.UUID,
    action,
):
    """Execute one claimed operation with full operation/run fencing."""
    operation_lease = acquire_operation_lease(operation_id)
    if operation_lease is None:
        raise OperationBusy(f"Operation {operation_id} is already running.")
    run_lease = None
    claim = None
    try:
        with session_scope() as session:
            claim = operations.claim_operation(session, operation_id)
        if claim is None:
            raise OperationBusy(
                f"Operation {operation_id} is not claimable."
            )
        try:
            run_lease = acquire_run_execution(
                run_id,
                operation_id=operation_id,
                operation_lock_generation=claim.lock_generation,
                execution_attempt=claim.execution_attempt,
            )
        except RunExecutionOwnershipError as error:
            raise OperationBusy(str(error)) from error
        if run_lease is None:
            # Keep the operation recoverable instead of leaving it RUNNING with
            # no executor.  The operation lease still proves ownership here.
            with session_scope() as session:
                operations.mark_retry(
                    session,
                    operation_id,
                    f"Run {run_id} is already being executed.",
                    delay_seconds=0,
                    lock_generation=claim.lock_generation,
                    execution_attempt=claim.execution_attempt,
                    log_event=False,
                )
            raise RunBusy(f"Run {run_id} is already being executed.")

        try:
            with execution_fence(run_lease, operation_lease=operation_lease):
                result = action(run_lease)
                with session_scope() as session:
                    if not operations.mark_succeeded(
                        session,
                        operation_id,
                        lock_generation=claim.lock_generation,
                        execution_attempt=claim.execution_attempt,
                    ):
                        raise LeaseLost(
                            "Operation ownership changed before success was recorded."
                        )
            return result
        except (LeaseLost, RunExecutionOwnershipError):
            raise
        except BaseException as error:
            if run_lease is not None and claim is not None:
                try:
                    with execution_fence(
                        run_lease, operation_lease=operation_lease
                    ):
                        with session_scope() as session:
                            operations.mark_failed(
                                session,
                                operation_id,
                                f"{type(error).__name__}: {error}",
                                lock_generation=claim.lock_generation,
                                execution_attempt=claim.execution_attempt,
                            )
                except (LeaseLost, RunExecutionOwnershipError):
                    pass
            raise
    finally:
        if run_lease is not None:
            run_lease.release()
        operation_lease.release()


def enqueue_operation(
    *,
    run_id: uuid.UUID,
    operation_type: str,
    operation_id: uuid.UUID | None = None,
    request_key: str | None = None,
    request_hash: str = "",
    stage_key: str | None = None,
    expected_revision: int | None = None,
    baseline_state: dict | None = None,
    payload: dict | None = None,
    log_queued: bool = True,
) -> uuid.UUID:
    """Create a queued operation under the run-scoped command lease."""
    operation_id = operation_id or uuid.uuid4()
    request_key = request_key or f"{operation_type}:{run_id}:{operation_id}"
    with command_scope(run_command_key(run_id)):
        with session_scope() as session:
            operations.create_operation(
                session,
                operation_id=operation_id,
                request_key=request_key,
                request_hash=request_hash,
                run_id=run_id,
                operation_type=operation_type,
                stage_key=stage_key,
                expected_revision=expected_revision,
                baseline_state=baseline_state,
                payload=payload,
                log_queued=log_queued,
            )
    return operation_id


def _fail_run_under_fence(
    session: Session,
    run_id: uuid.UUID,
    message: str,
    *,
    operation_id: uuid.UUID,
) -> None:
    run = session.get(WorkflowRun, run_id)
    if run is None or run.status in {"COMPLETED", "CANCELLED", "FAILED"}:
        return
    runs_repo.set_run_status(
        session,
        run,
        "FAILED",
        mark_completed=True,
        error_message=message,
    )
    run.pause_reason = None
    events.log_event(
        session,
        run_id=run_id,
        event_type=events.RUN_FAILED,
        description=message,
        metadata={"operation_id": str(operation_id)},
    )


def fail_queued_operation(
    operation_id: uuid.UUID,
    run_id: uuid.UUID,
    message: str,
    *,
    fail_run: bool = False,
) -> bool:
    """Fail a QUEUED operation under operation ownership.

    If the run lease can also be acquired, the operation/run transition is
    fully fenced.  If another worker already owns the run, only the operation
    row is failed (still under its operation lease and a generation-checked
    conditional UPDATE); the run is left untouched.
    """
    operation_lease = acquire_operation_lease(operation_id)
    if operation_lease is None:
        return False
    run_lease = None
    try:
        with session_scope() as session:
            claim = operations.claim_operation(session, operation_id)
        if claim is None:
            return False
        try:
            run_lease = acquire_run_execution(
                run_id,
                operation_id=operation_id,
                operation_lock_generation=claim.lock_generation,
                execution_attempt=claim.execution_attempt,
            )
        except RunExecutionOwnershipError:
            return False
        if run_lease is None:
            with session_scope() as session:
                operations.mark_failed(
                    session,
                    operation_id,
                    message,
                    lock_generation=claim.lock_generation,
                    execution_attempt=claim.execution_attempt,
                    log_event=False,
                )
            return True
        with execution_fence(run_lease, operation_lease=operation_lease):
            with session_scope() as session:
                operation = operations.mark_failed(
                    session,
                    operation_id,
                    message,
                    lock_generation=claim.lock_generation,
                    execution_attempt=claim.execution_attempt,
                )
                if operation is None:
                    return False
                if fail_run:
                    _fail_run_under_fence(
                        session,
                        run_id,
                        message,
                        operation_id=operation_id,
                    )
        return True
    finally:
        if run_lease is not None:
            run_lease.release()
        operation_lease.release()


def retry_queued_operation(
    operation_id: uuid.UUID,
    run_id: uuid.UUID,
    message: str,
    *,
    delay_seconds: float,
) -> bool:
    """Requeue a QUEUED operation under operation/run ownership."""
    operation_lease = acquire_operation_lease(operation_id)
    if operation_lease is None:
        return False
    run_lease = None
    try:
        with session_scope() as session:
            claim = operations.claim_operation(session, operation_id)
        if claim is None:
            return False
        try:
            run_lease = acquire_run_execution(
                run_id,
                operation_id=operation_id,
                operation_lock_generation=claim.lock_generation,
                execution_attempt=claim.execution_attempt,
            )
        except RunExecutionOwnershipError:
            return False
        if run_lease is None:
            with session_scope() as session:
                operations.mark_retry(
                    session,
                    operation_id,
                    message,
                    delay_seconds=delay_seconds,
                    lock_generation=claim.lock_generation,
                    execution_attempt=claim.execution_attempt,
                    log_event=False,
                )
            return True
        with execution_fence(run_lease, operation_lease=operation_lease):
            with session_scope() as session:
                return (
                    operations.mark_retry(
                        session,
                        operation_id,
                        message,
                        delay_seconds=delay_seconds,
                        lock_generation=claim.lock_generation,
                        execution_attempt=claim.execution_attempt,
                    )
                    is not None
                )
    finally:
        if run_lease is not None:
            run_lease.release()
        operation_lease.release()


def fail_operation_if_owned(
    operation_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    lock_generation: int | None,
    execution_attempt: int | None,
    error: str,
) -> bool:
    """Conditional failure transition used by detached future callbacks."""
    if lock_generation is None:
        return False
    operation_lease = acquire_operation_lease(operation_id)
    if operation_lease is None:
        return False
    run_lease = None
    try:
        with session_scope() as session:
            operation = operations.get_operation(session, operation_id)
            if (
                operation is None
                or operation.run_id != run_id
                or operation.status != "RUNNING"
                or operation.lock_generation != lock_generation
                or (
                    execution_attempt is not None
                    and operation.execution_attempt != execution_attempt
                )
            ):
                return False
            attempt = operation.execution_attempt
        try:
            run_lease = acquire_run_execution(
                run_id,
                operation_id=operation_id,
                operation_lock_generation=lock_generation,
                execution_attempt=attempt,
            )
        except RunExecutionOwnershipError:
            return False
        if run_lease is None:
            with session_scope() as session:
                return (
                    operations.mark_failed(
                        session,
                        operation_id,
                        error,
                        lock_generation=lock_generation,
                        execution_attempt=attempt,
                        log_event=False,
                    )
                    is not None
                )
        with execution_fence(run_lease, operation_lease=operation_lease):
            with session_scope() as session:
                return (
                    operations.mark_failed(
                        session,
                        operation_id,
                        error,
                        lock_generation=lock_generation,
                        execution_attempt=attempt,
                    )
                    is not None
                )
    finally:
        if run_lease is not None:
            run_lease.release()
        operation_lease.release()
