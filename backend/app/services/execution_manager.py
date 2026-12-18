"""Durable in-process background operation execution and recovery."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Callable

from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError, wait

from sqlalchemy import select

from ..config import get_settings
from ..db.fencing import LeaseLost, execution_fence
from ..db.models import WorkflowRun
from ..db.repositories import operations
from ..db.session import session_scope
from .lifecycle_service import edit_stage_result, regenerate_stage
from .operation_execution import (
    fail_operation_if_owned,
    fail_queued_operation,
    retry_queued_operation,
)
from .recovery_service import recover_interrupted_runs
from .run_locks import (
    RunExecutionOwnershipError,
    acquire_operation_lease,
    acquire_run_execution,
    probe_operation_lock,
    probe_run_lock,
)
from .run_service import _finalize_failure, resume_run
from .workflow_executor import RunBusy

logger = logging.getLogger(__name__)


class OperationBusy(RuntimeError):
    """Another executor already holds the operation lock."""


@dataclass(frozen=True)
class SubmissionResult:
    accepted: bool
    reason: str
    future: Future | None = None
    operation_id: uuid.UUID | None = None


@dataclass
class FutureRecord:
    future: Future
    operation_id: uuid.UUID
    run_id: uuid.UUID
    lock_generation: int | None = None
    execution_attempt: int | None = None


@dataclass(frozen=True)
class OperationSnapshot:
    operation_id: uuid.UUID
    run_id: uuid.UUID
    operation_type: str
    stage_key: str | None
    expected_revision: int | None
    baseline_state: dict
    payload: dict | None
    status: str
    attempts: int
    next_attempt_at: object | None


class ExecutionManager:
    def __init__(
        self,
        max_workers: int = 2,
        *,
        provider_factory: Callable[[], object] | None = None,
        reconcile_interval_seconds: float | None = None,
        max_attempts: int | None = None,
        base_delay_seconds: float = 15.0,
        max_delay_seconds: float = 300.0,
    ) -> None:
        settings = get_settings()
        self._pool = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="architectai-run",
        )
        self._records: dict[uuid.UUID, FutureRecord] = {}
        self._completed_runs: set[uuid.UUID] = set()
        self._lock = threading.Lock()
        self._shutting_down = False
        self.provider_factory = provider_factory
        self.reconcile_interval_seconds = (
            reconcile_interval_seconds
            if reconcile_interval_seconds is not None
            else getattr(settings, "queue_reconcile_interval_seconds", 30)
        )
        self.max_attempts = (
            max_attempts
            if max_attempts is not None
            else getattr(settings, "queue_max_attempts", 5)
        )
        self.base_delay_seconds = base_delay_seconds
        self.max_delay_seconds = max_delay_seconds
        self._reconciler_stop = threading.Event()
        self._reconciler_thread: threading.Thread | None = None

    # -- submission ---------------------------------------------------------
    def submit(
        self,
        operation_id: uuid.UUID,
        run_id: uuid.UUID,
        action: Callable[["RunExecutionLease"], object],
    ) -> SubmissionResult:
        with self._lock:
            if self._shutting_down:
                return SubmissionResult(False, "pool_closed", operation_id=operation_id)
            existing = self._records.get(operation_id)
            if existing is not None and not existing.future.done():
                return SubmissionResult(
                    False, "already_running", existing.future, operation_id
                )
            conflicting = next(
                (
                    record
                    for record in self._records.values()
                    if record.run_id == run_id
                    and record.operation_id != operation_id
                    and not record.future.done()
                ),
                None,
            )
            if conflicting is not None:
                return SubmissionResult(False, "run_busy", operation_id=operation_id)
            future = self._pool.submit(self._run_operation, operation_id, run_id, action)
            # Register the callback only after the lock is released. If the
            # future already finished, Python invokes the callback in this
            # thread; it must not re-enter the lock held during registration.
            self._records[operation_id] = FutureRecord(future, operation_id, run_id)
        future.add_done_callback(
            lambda done: self._on_done(operation_id, done)
        )
        return SubmissionResult(True, "accepted", future, operation_id)

    def _run_operation(
        self,
        operation_id: uuid.UUID,
        run_id: uuid.UUID,
        action: Callable[["RunExecutionLease"], object],
    ) -> object:
        operation_lease = acquire_operation_lease(operation_id)
        if operation_lease is None:
            logger.info("Operation %s is already running elsewhere.", operation_id)
            return None
        claim = None
        run_lease = None
        operation_type: str | None = None
        try:
            with session_scope() as session:
                claim = operations.claim_operation(session, operation_id)
            if claim is None:
                return None
            with self._lock:
                record = self._records.get(operation_id)
                if record is not None:
                    record.lock_generation = claim.lock_generation
                    record.execution_attempt = claim.execution_attempt
            try:
                run_lease = acquire_run_execution(
                    run_id,
                    operation_id=operation_id,
                    operation_lock_generation=claim.lock_generation,
                    execution_attempt=claim.execution_attempt,
                )
            except RunExecutionOwnershipError as error:
                logger.info(
                    "Operation %s lost ownership before run acquisition: %s",
                    operation_id,
                    error,
                )
                return None
            if run_lease is None:
                raise RunBusy(f"Run {run_id} is already being executed.")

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
        except (RunBusy, OperationBusy) as error:
            with session_scope() as session:
                operations.mark_retry(
                    session,
                    operation_id,
                    str(error),
                    delay_seconds=self._backoff_for(operation_id),
                    lock_generation=claim.lock_generation if claim else None,
                    execution_attempt=claim.execution_attempt if claim else None,
                )
            # The operation state is the source of truth. A busy lock is not a
            # failed Future; the reconciler will pick it up after backoff.
            return None
        except (asyncio.CancelledError, concurrent.futures.CancelledError) as error:
            with session_scope() as session:
                operations.mark_retry(
                    session,
                    operation_id,
                    f"Cancelled: {error}",
                    delay_seconds=self._backoff_for(operation_id),
                    lock_generation=claim.lock_generation if claim else None,
                    execution_attempt=claim.execution_attempt if claim else None,
                )
            return None
        except (LeaseLost, RunExecutionOwnershipError) as error:
            logger.warning(
                "Operation %s lost ownership; no state was overwritten: %s",
                operation_id,
                error,
            )
            return None
        except Exception as error:
            logger.exception("Background operation %s failed", operation_id)
            with session_scope() as session:
                snapshot = operations.get_operation(session, operation_id)
                operation_type = snapshot.operation_type if snapshot else None

            ownership_lost = False
            if claim is not None and run_lease is not None:
                try:
                    with execution_fence(run_lease, operation_lease=operation_lease):
                        with session_scope() as session:
                            operations.mark_failed(
                                session,
                                operation_id,
                                str(error),
                                lock_generation=claim.lock_generation,
                                execution_attempt=claim.execution_attempt,
                            )
                except (LeaseLost, RunExecutionOwnershipError) as lease_error:
                    ownership_lost = True
                    logger.warning(
                        "Operation %s could not record failure after ownership loss: %s",
                        operation_id,
                        lease_error,
                    )
            else:
                ownership_lost = True

            if (
                not ownership_lost
                and run_lease is not None
                and operation_type in {"START_RUN", "RESUME_RUN"}
            ):
                # ``resume_run`` already finalizes failures raised by the
                # executor. Only finalize here if it failed before reaching
                # that path, so a single failure does not emit two RUN_FAILED
                # events.
                try:
                    with execution_fence(run_lease, operation_lease=operation_lease):
                        with session_scope() as session:
                            run = session.get(WorkflowRun, run_id)
                            already_failed = (
                                run is not None and run.status == "FAILED"
                            )
                        if not already_failed:
                            _finalize_failure(run_id, error)
                except (LeaseLost, RunExecutionOwnershipError) as lease_error:
                    logger.warning(
                        "Operation %s could not finalize run failure after "
                        "ownership loss: %s",
                        operation_id,
                        lease_error,
                    )
            raise
        finally:
            if run_lease is not None:
                run_lease.release()
            operation_lease.release()

    def _backoff_for(self, operation_id: uuid.UUID) -> float:
        with session_scope() as session:
            operation = operations.get_operation(session, operation_id)
            attempts = operation.attempts if operation else 0
        return min(
            self.base_delay_seconds * (2 ** max(0, attempts - 1)),
            self.max_delay_seconds,
        )

    def _on_done(self, operation_id: uuid.UUID, future: Future) -> None:
        try:
            with self._lock:
                record = self._records.get(operation_id)
            if future.cancelled():
                logger.warning("Operation %s future was cancelled.", operation_id)
                return
            try:
                error = future.exception()
            except BaseException as exc:  # noqa: BLE001 - callback boundary
                logger.critical(
                    "Operation %s raised a BaseException while reading future.",
                    operation_id,
                    exc_info=exc,
                )
                return
            if error is None:
                return
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                logger.critical(
                    "Process-level BaseException in operation %s",
                    operation_id,
                    exc_info=error,
                )
                return
            if isinstance(error, asyncio.CancelledError):
                logger.warning("Operation %s was cancelled.", operation_id)
                return
            if isinstance(error, concurrent.futures.CancelledError):
                logger.warning("Operation %s future was cancelled.", operation_id)
                return
            if not isinstance(error, Exception):
                logger.critical(
                    "Unhandled BaseException in operation %s",
                    operation_id,
                    exc_info=error,
                )
                return
            if isinstance(error, (RunBusy, OperationBusy)):
                logger.info(
                    "Operation %s is waiting for an active lock: %s",
                    operation_id,
                    error,
                )
                return
            logger.error(
                "Unhandled background operation error for %s: %s",
                operation_id,
                error,
                exc_info=(type(error), error, error.__traceback__),
            )
            if record is None:
                return
            changed = fail_operation_if_owned(
                operation_id,
                record.run_id,
                lock_generation=record.lock_generation,
                execution_attempt=record.execution_attempt,
                error=str(error),
            )
            if not changed:
                logger.warning(
                    "Operation %s callback found no owned RUNNING operation; "
                    "state was left untouched.",
                    operation_id,
                )
        finally:
            with self._lock:
                record = self._records.get(operation_id)
                if record is not None and record.future is future:
                    self._records.pop(operation_id, None)
                    self._completed_runs.add(record.run_id)

    # -- inspection ---------------------------------------------------------
    def is_operation_running(self, operation_id: uuid.UUID) -> bool:
        with self._lock:
            record = self._records.get(operation_id)
        return record is not None and not record.future.done()

    def is_running(self, run_id: uuid.UUID) -> bool:
        with self._lock:
            return any(
                record.run_id == run_id and not record.future.done()
                for record in self._records.values()
            )

    def wait(self, run_id: uuid.UUID, timeout: float = 120.0) -> bool:
        with self._lock:
            record = next(
                (
                    item
                    for item in self._records.values()
                    if item.run_id == run_id
                ),
                None,
            )
        if record is None:
            with self._lock:
                return run_id in self._completed_runs
        try:
            record.future.result(timeout=timeout)
        except TimeoutError:
            return False
        except BaseException:
            return True
        return True

    def wait_all(self, timeout: float = 120.0) -> None:
        with self._lock:
            futures = [record.future for record in self._records.values()]
        if futures:
            wait(futures, timeout=timeout)

    def shutdown(self, wait_for: bool = False, timeout: float = 10.0) -> None:
        with self._lock:
            self._shutting_down = True
        self.stop_reconciler()
        if wait_for:
            with self._lock:
                futures = [record.future for record in self._records.values()]
            if futures:
                done, not_done = wait(futures, timeout=timeout)
                if not_done:
                    logger.warning(
                        "%d background operations did not finish before shutdown.",
                        len(not_done),
                    )
        self._pool.shutdown(wait=False, cancel_futures=False)

    # -- reconciler ---------------------------------------------------------
    def start_reconciler(self) -> None:
        if self._reconciler_thread is not None:
            return
        self._reconciler_stop.clear()
        self._reconciler_thread = threading.Thread(
            target=self._reconciler_loop,
            name="architectai-queue-reconciler",
            daemon=True,
        )
        self._reconciler_thread.start()

    def stop_reconciler(self) -> None:
        self._reconciler_stop.set()
        thread = self._reconciler_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=5)
        self._reconciler_thread = None

    def _reconciler_loop(self) -> None:
        while not self._reconciler_stop.wait(self.reconcile_interval_seconds):
            try:
                self.reconcile_once()
            except Exception:
                logger.exception("Pending operation reconciliation failed.")

    def reconcile_once(self) -> None:
        with session_scope() as session:
            snapshots = [
                OperationSnapshot(
                    operation_id=item.operation_id,
                    run_id=item.run_id,
                    operation_type=item.operation_type,
                    stage_key=item.stage_key,
                    expected_revision=item.expected_revision,
                    baseline_state=dict(item.baseline_state or {}),
                    payload=dict(item.payload) if item.payload else None,
                    status=item.status,
                    attempts=item.attempts,
                    next_attempt_at=item.next_attempt_at,
                )
                for item in operations.due_operations(session)
            ]
        for snapshot in snapshots:
            self._reconcile_operation(snapshot)
        # Runs whose worker lost ownership stay RUNNING until this pauses them;
        # running it every tick means no restart is needed.
        recover_interrupted_runs(
            stale_after_seconds=get_settings().recovery_stale_seconds,
            pause_reason="execution_interrupted",
        )

    def _reconcile_operation(self, snapshot: OperationSnapshot) -> None:
        if self.is_operation_running(snapshot.operation_id):
            return
        if probe_operation_lock(snapshot.operation_id) or probe_run_lock(snapshot.run_id):
            return
        if snapshot.status == "RUNNING":
            self._reconcile_running_operation(snapshot)
            return
        if snapshot.attempts >= self.max_attempts:
            fail_queued_operation(
                snapshot.operation_id,
                snapshot.run_id,
                "Background operation retry limit exhausted.",
                fail_run=snapshot.operation_type in {"START_RUN", "RESUME_RUN"},
            )
            return
        if self.provider_factory is None:
            retry_queued_operation(
                snapshot.operation_id,
                snapshot.run_id,
                "Provider factory is unavailable.",
                delay_seconds=self._backoff_for(snapshot.operation_id),
            )
            return
        try:
            action = self._action_for(snapshot)
        except Exception as error:
            logger.exception("Could not build operation %s", snapshot.operation_id)
            retry_queued_operation(
                snapshot.operation_id,
                snapshot.run_id,
                f"Could not construct operation: {error}",
                delay_seconds=self._backoff_for(snapshot.operation_id),
            )
            return
        self.submit(snapshot.operation_id, snapshot.run_id, action)

    def _reconcile_running_operation(self, snapshot: OperationSnapshot) -> None:
        """Recover an orphaned RUNNING operation under a fresh fenced lease."""
        operation_lease = acquire_operation_lease(snapshot.operation_id)
        if operation_lease is None:
            return
        run_lease = None
        try:
            with session_scope() as session:
                operation = operations.get_operation(
                    session, snapshot.operation_id
                )
                if (
                    operation is None
                    or operation.status != "RUNNING"
                    or operation.run_id != snapshot.run_id
                ):
                    return
                generation = operation.lock_generation
                attempt = operation.execution_attempt
            try:
                run_lease = acquire_run_execution(
                    snapshot.run_id,
                    operation_id=snapshot.operation_id,
                    operation_lock_generation=generation,
                    execution_attempt=attempt,
                )
            except RunExecutionOwnershipError:
                return
            if run_lease is None:
                return
            try:
                with execution_fence(
                    run_lease, operation_lease=operation_lease
                ):
                    with session_scope() as session:
                        if operations.has_result_persisted(
                            session,
                            snapshot.operation_id,
                            execution_attempt=attempt,
                            revision=snapshot.expected_revision,
                        ):
                            operations.mark_succeeded(
                                session,
                                snapshot.operation_id,
                                lock_generation=generation,
                                execution_attempt=attempt,
                            )
                        else:
                            operations.mark_recovery_required(
                                session,
                                snapshot.operation_id,
                                "Operation was RUNNING without a persisted result "
                                "for its current execution attempt.",
                                lock_generation=generation,
                                execution_attempt=attempt,
                            )
            except (LeaseLost, RunExecutionOwnershipError):
                logger.warning(
                    "Could not recover RUNNING operation %s; ownership changed.",
                    snapshot.operation_id,
                )
        finally:
            if run_lease is not None:
                run_lease.release()
            operation_lease.release()

    def _action_for(self, snapshot: OperationSnapshot):
        factory = self.provider_factory
        if factory is None:
            raise RuntimeError("Provider factory is unavailable.")
        if snapshot.operation_type in {"START_RUN", "RESUME_RUN"}:
            def action(lease):
                return resume_run(
                    snapshot.run_id,
                    factory(),
                    operation_id=snapshot.operation_id,
                    run_lease=lease,
                    execution_attempt=lease.execution_attempt or 1,
                )
            return action
        if snapshot.operation_type == "EDIT_STAGE":
            payload = snapshot.payload or {}
            stage_key = snapshot.stage_key
            if not stage_key or not payload:
                raise ValueError("Edit operation has no stage/payload.")
            def action(lease):
                return edit_stage_result(
                    snapshot.run_id,
                    stage_key,
                    dict(payload.get("payload") or {}),
                    provider=factory(),
                    comment=payload.get("comment"),
                    operation_id=snapshot.operation_id,
                    execution_attempt=lease.execution_attempt or 1,
                )
            return action
        if snapshot.operation_type == "REGENERATE_STAGE":
            stage_key = snapshot.stage_key
            if not stage_key:
                raise ValueError("Regenerate operation has no stage.")
            def action(lease):
                return regenerate_stage(
                    snapshot.run_id,
                    stage_key,
                    provider=factory(),
                    operation_id=snapshot.operation_id,
                    run_lease=lease,
                    execution_attempt=lease.execution_attempt or 1,
                )
            return action
        raise ValueError(f"Unsupported operation type: {snapshot.operation_type}")


def recover_and_queue(
    manager: ExecutionManager,
    *,
    provider_factory: Callable[[], object] | None = None,
) -> list[uuid.UUID]:
    """Startup hook: recover stale RUNNING runs and queue durable operations."""
    if provider_factory is not None:
        manager.provider_factory = provider_factory
    settings = get_settings()
    recovered = recover_interrupted_runs(
        stale_after_seconds=settings.recovery_stale_seconds
    )
    manager.reconcile_once()
    return recovered


# Type-only import kept at the bottom to avoid a circular import at module load.
from .run_locks import RunExecutionLease  # noqa: E402
