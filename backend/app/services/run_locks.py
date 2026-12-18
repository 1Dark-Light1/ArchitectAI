"""PostgreSQL advisory-lock leases and run execution fencing.

A lease owns a dedicated DB connection for its entire lifetime.  Run execution
additionally carries ``run_lock_generation`` and the operation generations so
fenced write sessions can prove ownership in the same transaction as a write.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db.fencing import command_fence, current_fence, execution_fence
from ..db.session import get_engine

logger = logging.getLogger(__name__)

_ACTIVE_RUN_STATUSES = {"PENDING", "RUNNING", "PAUSED", "NEEDS_REVIEW"}


class RunExecutionOwnershipError(RuntimeError):
    """The operation no longer owns the run execution slot."""


class RunBusy(RuntimeError):
    """Another worker or command already owns the run."""


class AdvisoryLease:
    scope = "advisory"

    def __init__(self, connection: Connection, key: str) -> None:
        self._connection = connection
        self.key = key
        self._released = False

    @property
    def connection(self) -> Connection:
        return self._connection

    def is_valid(self) -> bool:
        return (
            not self._released
            and not self._connection.closed
            and not self._connection.invalidated
        )

    def assert_valid(self) -> None:
        if not self.is_valid():
            raise RuntimeError(f"{self.scope} lease {self.key} is not held.")

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        connection = self._connection
        try:
            if connection.closed or connection.invalidated:
                return
            try:
                # A lease release must never act as an implicit commit.  Any
                # transaction still open here belongs to failed/aborted work.
                if connection.in_transaction():
                    connection.rollback()
                connection.execute(
                    text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
                    {"key": self.key},
                )
                connection.commit()
            except Exception:
                logger.warning(
                    "Failed to release %s lease %s; invalidating connection.",
                    self.scope,
                    self.key,
                    exc_info=True,
                )
                connection.invalidate()
        finally:
            connection.close()

    def __enter__(self) -> "AdvisoryLease":
        self.assert_valid()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.release()


class RunExecutionLease(AdvisoryLease):
    scope = "run"

    def __init__(
        self,
        connection: Connection,
        key: str,
        run_id: uuid.UUID,
        *,
        run_lock_generation: int | None = None,
        operation_id: uuid.UUID | None = None,
        operation_lock_generation: int | None = None,
        execution_attempt: int | None = None,
    ) -> None:
        super().__init__(connection, key)
        self.run_id = run_id
        self.run_lock_generation = run_lock_generation
        self.operation_id = operation_id
        self.operation_lock_generation = operation_lock_generation
        self.execution_attempt = execution_attempt

    def assert_valid_for(self, run_id: uuid.UUID) -> None:
        self.assert_valid()
        if self.run_id != run_id:
            raise RuntimeError(
                f"Run lease is for {self.run_id}, not {run_id}."
            )

    def assert_generation(self, run_lock_generation: int) -> None:
        if self.run_lock_generation != run_lock_generation:
            raise RuntimeError(
                f"Run lease generation is {self.run_lock_generation}, "
                f"not {run_lock_generation}."
            )


class OperationLease(AdvisoryLease):
    scope = "operation"

    def __init__(
        self,
        connection: Connection,
        key: str,
        operation_id: uuid.UUID,
    ) -> None:
        super().__init__(connection, key)
        self.operation_id = operation_id

    def assert_valid_for(self, operation_id: uuid.UUID) -> None:
        self.assert_valid()
        if self.operation_id != operation_id:
            raise RuntimeError(
                f"Operation lease is for {self.operation_id}, not {operation_id}."
            )


class CommandLease(AdvisoryLease):
    """Short-lived advisory ownership for a non-execution command."""

    scope = "command"


def _run_key(run_id: uuid.UUID) -> str:
    return str(run_id)


def _operation_key(operation_id: uuid.UUID) -> str:
    return f"operation:{operation_id}"


def run_command_key(run_id: uuid.UUID) -> str:
    return f"command:run:{run_id}"


def project_command_key(project_id: uuid.UUID) -> str:
    return f"command:project:{project_id}"


def candidate_command_key(operation_id: uuid.UUID) -> str:
    return f"command:candidate:{operation_id}"


def _try_acquire(key: str) -> Connection | None:
    connection = get_engine().connect()
    acquired = connection.execute(
        text("select pg_try_advisory_lock(hashtextextended(:key, 0))"),
        {"key": key},
    ).scalar()
    # End the implicit transaction opened by the SELECT; the session-level
    # advisory lock survives the commit.
    connection.commit()
    if not acquired:
        connection.close()
        return None
    return connection


def _acquire_blocking(key: str) -> Connection:
    connection = get_engine().connect()
    try:
        connection.execute(
            text("select pg_advisory_lock(hashtextextended(:key, 0))"),
            {"key": key},
        )
        connection.commit()
        return connection
    except BaseException:
        connection.invalidate()
        connection.close()
        raise


def _release_after_failure(connection: Connection, key: str) -> None:
    try:
        if connection.closed or connection.invalidated:
            return
        try:
            if connection.in_transaction():
                connection.rollback()
            connection.execute(
                text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
                {"key": key},
            )
            connection.commit()
        except Exception:
            logger.warning(
                "Failed to release advisory lock %s after acquisition failure.",
                key,
                exc_info=True,
            )
            connection.invalidate()
    finally:
        connection.close()


def acquire_run_lease(run_id: uuid.UUID) -> RunExecutionLease | None:
    key = _run_key(run_id)
    connection = _try_acquire(key)
    if connection is None:
        return None
    return RunExecutionLease(connection, key, run_id)


def acquire_run_execution(
    run_id: uuid.UUID,
    *,
    operation_id: uuid.UUID,
    operation_lock_generation: int,
    execution_attempt: int,
) -> RunExecutionLease | None:
    """Acquire the run advisory lock and bind the operation to a run generation.

    Lock order is operation row ``FOR UPDATE`` -> run row update -> operation
    row update, matching the global operation -> run order.
    """
    key = _run_key(run_id)
    connection = _try_acquire(key)
    if connection is None:
        return None
    try:
        with connection.begin():
            operation_row = connection.execute(
                text(
                    "select operation_id from workflow.background_operations "
                    "where operation_id = :operation_id and run_id = :run_id "
                    "and status = 'RUNNING' "
                    "and lock_generation = :operation_lock_generation "
                    "and execution_attempt = :execution_attempt "
                    "for update"
                ),
                {
                    "operation_id": operation_id,
                    "run_id": run_id,
                    "operation_lock_generation": operation_lock_generation,
                    "execution_attempt": execution_attempt,
                },
            ).first()
            if operation_row is None:
                raise RunExecutionOwnershipError(
                    "Operation ownership changed before run acquisition."
                )

            run_row = connection.execute(
                text(
                    "select run_lock_generation, status "
                    "from workflow.workflow_runs where id = :run_id "
                    "for update"
                ),
                {"run_id": run_id},
            ).one_or_none()
            if run_row is None:
                raise RuntimeError(f"Run {run_id} disappeared.")
            current_generation = int(run_row[0])
            status = str(run_row[1])
            if status in {"PENDING", "RUNNING", "PAUSED", "NEEDS_REVIEW"}:
                run_generation = connection.execute(
                    text(
                        "update workflow.workflow_runs "
                        "set run_lock_generation = run_lock_generation + 1 "
                        "where id = :run_id "
                        "returning run_lock_generation"
                    ),
                    {"run_id": run_id},
                ).scalar_one()
            else:
                # Terminal runs are no-op executions; do not consume a new
                # execution generation.
                run_generation = current_generation

            updated = connection.execute(
                text(
                    "update workflow.background_operations "
                    "set run_lock_generation = :run_generation "
                    "where operation_id = :operation_id and run_id = :run_id "
                    "and status = 'RUNNING' "
                    "and lock_generation = :operation_lock_generation "
                    "and execution_attempt = :execution_attempt"
                ),
                {
                    "run_generation": run_generation,
                    "operation_id": operation_id,
                    "run_id": run_id,
                    "operation_lock_generation": operation_lock_generation,
                    "execution_attempt": execution_attempt,
                },
            ).rowcount
            if not updated:
                raise RunExecutionOwnershipError(
                    "Operation ownership changed while binding run generation."
                )
        return RunExecutionLease(
            connection,
            key,
            run_id,
            run_lock_generation=run_generation,
            operation_id=operation_id,
            operation_lock_generation=operation_lock_generation,
            execution_attempt=execution_attempt,
        )
    except BaseException:
        _release_after_failure(connection, key)
        raise


def acquire_operation_lease(
    operation_id: uuid.UUID,
) -> OperationLease | None:
    key = _operation_key(operation_id)
    connection = _try_acquire(key)
    if connection is None:
        return None
    return OperationLease(connection, key, operation_id)


def acquire_command(
    key: str, *, blocking: bool = True
) -> CommandLease | None:
    connection = _acquire_blocking(key) if blocking else _try_acquire(key)
    if connection is None:
        return None
    return CommandLease(connection, key)


def acquire_run_command(run_id: uuid.UUID) -> RunExecutionLease | None:
    """Acquire run advisory ownership for a short-lived non-operation command."""
    key = _run_key(run_id)
    connection = _try_acquire(key)
    if connection is None:
        return None
    try:
        with connection.begin():
            run_row = connection.execute(
                text(
                    "select run_lock_generation, status "
                    "from workflow.workflow_runs where id = :run_id "
                    "for update"
                ),
                {"run_id": run_id},
            ).one_or_none()
            if run_row is None:
                raise RuntimeError(f"Run {run_id} disappeared.")
            current_generation = int(run_row[0])
            status = str(run_row[1])
            if status in _ACTIVE_RUN_STATUSES:
                run_generation = connection.execute(
                    text(
                        "update workflow.workflow_runs "
                        "set run_lock_generation = run_lock_generation + 1 "
                        "where id = :run_id "
                        "returning run_lock_generation"
                    ),
                    {"run_id": run_id},
                ).scalar_one()
            else:
                run_generation = current_generation
        return RunExecutionLease(
            connection,
            key,
            run_id,
            run_lock_generation=run_generation,
        )
    except BaseException:
        _release_after_failure(connection, key)
        raise


@contextmanager
def run_command_scope(run_id: uuid.UUID):
    """Fence a command against the run execution ownership slot."""
    if current_fence() is not None:
        yield current_fence()
        return
    lease = acquire_run_command(run_id)
    if lease is None:
        raise RunBusy(f"Run {run_id} is already being executed.")
    try:
        with execution_fence(lease):
            yield
    finally:
        lease.release()


@contextmanager
def command_scope(key: str, *, blocking: bool = True):
    """Fence a short-lived command against other commands with the same key."""
    if current_fence() is not None:
        yield current_fence()
        return
    lease = acquire_command(key, blocking=blocking)
    if lease is None:
        raise RunBusy(f"Command {key} is already running.")
    try:
        with command_fence(lease):
            yield
    finally:
        lease.release()


def probe_run_lock(run_id: uuid.UUID) -> bool:
    """Return True if another session currently holds the run lock."""
    key = _run_key(run_id)
    connection = _try_acquire(key)
    if connection is None:
        return True
    connection.execute(
        text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
        {"key": key},
    )
    connection.commit()
    connection.close()
    return False


def probe_operation_lock(operation_id: uuid.UUID) -> bool:
    key = _operation_key(operation_id)
    connection = _try_acquire(key)
    if connection is None:
        return True
    connection.execute(
        text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
        {"key": key},
    )
    connection.commit()
    connection.close()
    return False
