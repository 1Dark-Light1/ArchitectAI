"""Connection-bound ownership fencing for workflow writes.

Two ownership shapes are supported:

* run execution fence -- a run advisory lock plus optional operation lease,
  operation row generation/attempt, and run row generation;
* command fence -- a short-lived advisory command lock for non-execution
  commands (operation enqueue, cancellation, run creation).

Every critical write session must run under one of these fences.  The checks
execute on the connection that owns the lease, inside the transaction that is
about to write.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session


class LeaseLost(RuntimeError):
    """The worker no longer owns the operation/run execution slot."""


class UnfencedWrite(RuntimeError):
    """A fenced-only write was attempted without an active ownership context."""


@dataclass(frozen=True)
class FenceContext:
    connection: Connection
    run_id: uuid.UUID | None = None
    run_lock_generation: int | None = None
    operation_id: uuid.UUID | None = None
    operation_lock_generation: int | None = None
    execution_attempt: int | None = None
    operation_connection: Connection | None = None
    operation_key: str | None = None
    command_key: str | None = None


_FENCE: ContextVar[FenceContext | None] = ContextVar("workflow_fence", default=None)


def current_fence() -> FenceContext | None:
    return _FENCE.get()


def fence_active() -> bool:
    return _FENCE.get() is not None


def _advisory_lock_held(executor: Session | Connection, key: str) -> bool:
    return bool(
        executor.execute(
            text(
                "select exists ("
                "  select 1 from pg_locks "
                "  where locktype = 'advisory' and granted "
                "    and pid = pg_backend_pid() "
                "    and database = ("
                "      select oid from pg_database "
                "      where datname = current_database()"
                "    ) "
                "    and classid = ("
                "      (hashtextextended(:lock_key, 0)::bigint >> 32) "
                "      & 4294967295"
                "    )::oid "
                "    and objid = ("
                "      hashtextextended(:lock_key, 0)::bigint & 4294967295"
                "    )::oid "
                "    and objsubid = 1"
                ")"
            ),
            {"lock_key": key},
        ).scalar_one()
    )


@contextmanager
def execution_fence(lease, operation_lease=None) -> Iterator[FenceContext]:
    if lease.run_id is None or lease.run_lock_generation is None:
        raise RuntimeError("Run lease does not carry a run ownership generation.")
    if operation_lease is not None:
        if (
            lease.operation_id is None
            or lease.operation_lock_generation is None
            or lease.execution_attempt is None
        ):
            raise RuntimeError(
                "Operation lease was supplied but the run lease lacks operation data."
            )
    elif lease.operation_id is not None:
        raise RuntimeError(
            "Operation-bound run lease requires its operation lease for fencing."
        )
    fence = FenceContext(
        connection=lease.connection,
        run_id=lease.run_id,
        run_lock_generation=lease.run_lock_generation,
        operation_id=lease.operation_id,
        operation_lock_generation=lease.operation_lock_generation,
        execution_attempt=lease.execution_attempt,
        operation_connection=(
            operation_lease.connection if operation_lease is not None else None
        ),
        operation_key=(
            operation_lease.key if operation_lease is not None else None
        ),
    )
    token = _FENCE.set(fence)
    try:
        yield fence
    finally:
        _FENCE.reset(token)


@contextmanager
def command_fence(lease) -> Iterator[FenceContext]:
    """Fence a short-lived command that does not own a run execution slot."""
    if not getattr(lease, "key", None):
        raise RuntimeError("Command lease does not carry a key.")
    fence = FenceContext(
        connection=lease.connection,
        command_key=lease.key,
    )
    token = _FENCE.set(fence)
    try:
        yield fence
    finally:
        _FENCE.reset(token)


def assert_execution_owner(session: Session, fence: FenceContext) -> None:
    """Prove ownership in the transaction that is about to write.

    Run execution checks use this order: operation row -> run row.  A command
    fence only proves that its advisory command lock is still held; commands
    that additionally lock workflow rows do so in the same transaction.
    """
    bind = session.get_bind()
    if bind is not fence.connection:
        raise LeaseLost("Fenced session is not bound to the lease connection.")

    try:
        if fence.command_key is not None:
            if not _advisory_lock_held(session, fence.command_key):
                raise LeaseLost("Command advisory lock is no longer held.")
            return

        if fence.run_id is None or fence.run_lock_generation is None:
            raise LeaseLost("Run fence is missing its ownership generation.")
        if not _advisory_lock_held(session, str(fence.run_id)):
            raise LeaseLost(
                "Run advisory lock is no longer held by this connection."
            )

        if fence.operation_connection is not None and fence.operation_key is not None:
            operation_connection = fence.operation_connection
            if operation_connection.closed:
                raise LeaseLost("Operation lease connection is closed.")
            operation_lock_held = _advisory_lock_held(
                operation_connection, fence.operation_key
            )
            operation_connection.commit()
            if not operation_lock_held:
                raise LeaseLost("Operation advisory lock is no longer held.")

        if fence.operation_id is not None:
            operation = session.execute(
                text(
                    "select 1 from workflow.background_operations "
                    "where operation_id = :operation_id and run_id = :run_id "
                    "and status = 'RUNNING' "
                    "and lock_generation = :operation_lock_generation "
                    "and execution_attempt = :execution_attempt "
                    "for update"
                ),
                {
                    "operation_id": fence.operation_id,
                    "run_id": fence.run_id,
                    "operation_lock_generation": fence.operation_lock_generation,
                    "execution_attempt": fence.execution_attempt,
                },
            ).first()
            if operation is None:
                raise LeaseLost(
                    "Operation ownership/generation no longer matches."
                )

        run = session.execute(
            text(
                "select status from workflow.workflow_runs "
                "where id = :run_id and run_lock_generation = :run_lock_generation "
                "for update"
            ),
            {
                "run_id": fence.run_id,
                "run_lock_generation": fence.run_lock_generation,
            },
        ).first()
        if run is None:
            raise LeaseLost("Run ownership generation no longer matches.")
        if str(run[0]) == "CANCELLED":
            raise LeaseLost("Run was cancelled; the worker lost the right to write.")
    except LeaseLost:
        raise
    except DBAPIError as error:
        raise LeaseLost(
            "Database connection failed during ownership verification."
        ) from error
