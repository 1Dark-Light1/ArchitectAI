"""Real-PostgreSQL ownership, lease-loss and concurrency tests."""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select, text

from backend.app.db.fencing import LeaseLost, execution_fence
from backend.app.db.models import (
    BackgroundOperation,
    StageResultVersion,
    WorkflowRun,
    WorkflowStageExecution,
)
from backend.app.db.repositories import events
from backend.app.db.repositories import operations as operations_repo
from backend.app.db.repositories import results as results_repo
from backend.app.db.repositories import substages as substages_repo
from backend.app.db.session import get_engine, session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.execution_manager import (
    ExecutionManager,
    FutureRecord,
    OperationSnapshot,
)
from backend.app.services.lifecycle_service import approve_stage
from backend.app.services.operation_execution import (
    enqueue_operation,
    execute_operation_sync,
)
from backend.app.services.recovery_service import cancel_run
from backend.app.services.run_locks import (
    RunBusy,
    acquire_operation_lease,
    acquire_run_execution,
    run_command_scope,
)
from backend.app.services.run_service import resume_run, start_run
from backend.workflow_engine import SubstageEvent
from backend.tests.test_fencing import (
    _acquire,
    _event_count,
    _make_run_and_operation,
)


def _unlock(lease) -> None:
    lease.connection.execute(
        text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
        {"key": lease.key},
    )
    lease.connection.commit()


def _terminate(lease) -> None:
    pid = lease.connection.execute(text("select pg_backend_pid()")).scalar_one()
    lease.connection.commit()
    with get_engine().connect() as connection:
        connection.execute(text("select pg_terminate_backend(:pid)"), {"pid": pid})
        connection.commit()


@pytest.mark.parametrize(
    "error_factory",
    [asyncio.CancelledError, BaseException],
    ids=["asyncio-cancelled", "base-exception"],
)
def test_base_exception_after_flush_rolls_back(error_factory) -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        with pytest.raises(error_factory):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_BASE_EXCEPTION",
                    )
                    session.flush()
                    raise error_factory()
    finally:
        run_lease.release()
        operation_lease.release()
    assert _event_count(run_id, "FENCED_BASE_EXCEPTION") == 0


def test_both_lease_losses_reject_write() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        _unlock(operation_lease)
        _unlock(run_lease)
        with pytest.raises(LeaseLost):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_BOTH_LEASES_LOST",
                    )
    finally:
        run_lease.release()
        operation_lease.release()
    assert _event_count(run_id, "FENCED_BOTH_LEASES_LOST") == 0


def test_operation_backend_termination_maps_to_lease_lost() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        _terminate(operation_lease)
        with pytest.raises(LeaseLost):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_OPERATION_BACKEND_TERMINATED",
                    )
    finally:
        run_lease.release()
        operation_lease.release()
    assert _event_count(run_id, "FENCED_OPERATION_BACKEND_TERMINATED") == 0


def test_run_backend_termination_maps_to_lease_lost() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        _terminate(run_lease)
        with pytest.raises(LeaseLost):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_RUN_BACKEND_TERMINATED",
                    )
    finally:
        run_lease.release()
        operation_lease.release()
    assert _event_count(run_id, "FENCED_RUN_BACKEND_TERMINATED") == 0


def test_two_simultaneous_claims_have_one_winner() -> None:
    run_id, operation_id = _make_run_and_operation()
    barrier = threading.Barrier(2)
    outcomes: list[tuple] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        lease = acquire_operation_lease(operation_id)
        if lease is None:
            with lock:
                outcomes.append((None, None))
            return
        try:
            with session_scope() as session:
                claim = operations_repo.claim_operation(session, operation_id)
            with lock:
                outcomes.append((lease, claim))
        except BaseException:
            lease.release()
            raise

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    winners = [item for item in outcomes if item[1] is not None]
    assert len(winners) == 1
    assert len(outcomes) == 2
    lease, claim = winners[0]
    assert claim.execution_attempt == 1
    lease.release()


def test_claim_increments_execution_attempt_but_not_for_first_attempt() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, first_claim, run_lease = _acquire(run_id, operation_id)
    assert first_claim.execution_attempt == 1
    try:
        with session_scope() as session:
            operations_repo.mark_retry(
                session,
                operation_id,
                "retry for attempt test",
                delay_seconds=0,
                lock_generation=first_claim.lock_generation,
                execution_attempt=first_claim.execution_attempt,
            )
    finally:
        run_lease.release()
        operation_lease.release()

    second_operation_lease, second_claim, second_run_lease = _acquire(
        run_id, operation_id
    )
    try:
        assert second_claim.lock_generation > first_claim.lock_generation
        assert second_claim.execution_attempt == 2
        with execution_fence(
            second_run_lease, operation_lease=second_operation_lease
        ):
            with session_scope() as session:
                stage = session.scalar(
                    select(WorkflowStageExecution).where(
                        WorkflowStageExecution.workflow_run_id == run_id
                    )
                )
                assert stage is not None
                row = substages_repo.apply_event(
                    session,
                    run_id=run_id,
                    stage_execution=stage,
                    event=SubstageEvent(
                        stage_id=stage.stage_key,
                        substage="analysis",
                        attempt_number=1,
                        status="response_received",
                        occurred_at=datetime.now(timezone.utc),
                        response_text="attempt two checkpoint",
                        operation_id=operation_id,
                    ),
                    model_id=uuid.uuid4(),
                    operation_id=operation_id,
                    execution_attempt=second_claim.execution_attempt,
                )
                assert row.execution_attempt == 2
                assert row.operation_id == operation_id
    finally:
        second_run_lease.release()
        second_operation_lease.release()


def test_reconciler_probe_race_cannot_overwrite_new_owner(monkeypatch) -> None:
    run_id, operation_id = _make_run_and_operation()
    owner_ready = threading.Event()
    release_owner = threading.Event()
    holder: dict[str, object] = {}

    def owner_thread() -> None:
        operation_lease, claim, run_lease = _acquire(run_id, operation_id)
        holder["lease"] = operation_lease
        holder["claim"] = claim
        holder["run_lease"] = run_lease
        owner_ready.set()
        release_owner.wait(10)
        run_lease.release()
        operation_lease.release()

    thread = threading.Thread(target=owner_thread)
    thread.start()
    assert owner_ready.wait(10)
    claim = holder["claim"]

    snapshot = OperationSnapshot(
        operation_id=operation_id,
        run_id=run_id,
        operation_type="START_RUN",
        stage_key=None,
        expected_revision=None,
        baseline_state={},
        payload=None,
        status="QUEUED",
        attempts=0,
        next_attempt_at=None,
    )
    manager = ExecutionManager(max_workers=1, provider_factory=None)

    import backend.app.services.execution_manager as manager_module

    def probe(_value):
        return False

    monkeypatch.setattr(manager_module, "probe_operation_lock", probe)
    monkeypatch.setattr(manager_module, "probe_run_lock", probe)
    manager._reconcile_operation(snapshot)  # type: ignore[attr-defined]

    operation = _operation(operation_id)
    assert operation.status == "RUNNING"
    assert operation.lock_generation == claim.lock_generation
    assert operation.execution_attempt == claim.execution_attempt
    assert operation.attempts == 0
    assert _event_count(run_id, events.RUN_QUEUE_RETRY) == 0

    release_owner.set()
    thread.join(timeout=10)
    manager.shutdown(wait_for=True)


def test_on_done_cannot_fail_new_owner() -> None:
    run_id, operation_id = _make_run_and_operation()
    old_operation_lease, old_claim, old_run_lease = _acquire(run_id, operation_id)
    try:
        old_run_lease.release()
        old_operation_lease.release()
        with session_scope() as session:
            operations_repo.mark_retry(
                session,
                operation_id,
                "simulated old worker failure",
                delay_seconds=0,
                lock_generation=old_claim.lock_generation,
                execution_attempt=old_claim.execution_attempt,
            )
        new_operation_lease, new_claim, new_run_lease = _acquire(
            run_id, operation_id
        )
        try:
            manager = ExecutionManager(max_workers=1)
            future = concurrent.futures.Future()
            future.set_exception(RuntimeError("old callback failure"))
            manager._records[operation_id] = FutureRecord(  # type: ignore[attr-defined]
                future,
                operation_id,
                run_id,
                lock_generation=old_claim.lock_generation,
                execution_attempt=old_claim.execution_attempt,
            )
            manager._on_done(operation_id, future)  # type: ignore[attr-defined]

            operation = _operation(operation_id)
            assert operation.status == "RUNNING"
            assert operation.lock_generation == new_claim.lock_generation
            assert operation.execution_attempt == new_claim.execution_attempt
            manager.shutdown(wait_for=True)
        finally:
            new_run_lease.release()
            new_operation_lease.release()
    finally:
        # Leases may already have been released above; release is idempotent.
        old_run_lease.release()
        old_operation_lease.release()


class _BlockingProvider:
    provider_name = "fake"
    model = "fake-model"

    def __init__(self) -> None:
        self.inner = FakeProvider()
        self.started = threading.Event()
        self.release = threading.Event()
        self._blocked = False
        self._lock = threading.Lock()

    def _wait_once(self) -> None:
        with self._lock:
            should_block = not self._blocked
            self._blocked = True
        if should_block:
            self.started.set()
            self.release.wait(15)

    def complete(self, system_prompt, user_prompt, *, max_tokens):
        self._wait_once()
        return self.inner.complete(
            system_prompt, user_prompt, max_tokens=max_tokens
        )

    def complete_with_usage(self, *args, **kwargs):
        self._wait_once()
        return self.inner.complete_with_usage(*args, **kwargs)


def test_cancel_during_provider_call_cannot_be_overwritten() -> None:
    run_id, operation_id = _make_run_and_operation()
    provider = _BlockingProvider()
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            execute_operation_sync(
                operation_id,
                run_id,
                lambda lease: resume_run(
                    run_id,
                    provider,
                    operation_id=operation_id,
                    run_lease=lease,
                    execution_attempt=lease.execution_attempt or 1,
                ),
            )
        except BaseException as error:  # noqa: BLE001 - thread boundary
            errors.append(error)

    thread = threading.Thread(target=worker)
    thread.start()
    assert provider.started.wait(15)
    cancel_run(run_id)
    provider.release.set()
    thread.join(timeout=30)

    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        operation = operations_repo.get_operation(session, operation_id)
        assert run is not None and run.status == "CANCELLED"
        assert operation is not None and operation.status == "FAILED"
        assert session.scalar(
            select(func.count()).select_from(StageResultVersion)
        ) == 0
    assert _event_count(run_id, events.RESULT_PERSISTED) == 0
    assert errors and isinstance(errors[0], LeaseLost)


def test_lifecycle_command_cannot_enter_reverse_lock_order() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    holding = threading.Event()
    release = threading.Event()
    failures: list[BaseException] = []

    def holder() -> None:
        try:
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_LOCK_HOLDER",
                    )
                    holding.set()
                    release.wait(15)
        except BaseException as error:  # noqa: BLE001 - thread boundary
            failures.append(error)

    thread = threading.Thread(target=holder)
    thread.start()
    assert holding.wait(15)
    try:
        with pytest.raises(RunBusy):
            approve_stage(run_id, "PROJECT_ANALYSIS")
    finally:
        release.set()
        thread.join(timeout=15)
        run_lease.release()
        operation_lease.release()
    assert not failures


def test_two_managers_execute_one_action() -> None:
    run_id, operation_id = _make_run_and_operation()
    manager_a = ExecutionManager(max_workers=1)
    manager_b = ExecutionManager(max_workers=1)
    started = threading.Event()
    release = threading.Event()
    calls: list[str] = []

    def action(_lease):
        calls.append("run")
        started.set()
        assert release.wait(10)
        return "done"

    first = manager_a.submit(operation_id, run_id, action)
    second = manager_b.submit(operation_id, run_id, action)
    assert first.accepted and second.accepted
    assert started.wait(10)
    release.set()
    assert first.future is not None
    first.future.result(timeout=20)
    assert second.future is not None
    second.future.result(timeout=20)
    assert calls == ["run"]
    assert _operation(operation_id).status == "SUCCEEDED"
    manager_a.shutdown(wait_for=True)
    manager_b.shutdown(wait_for=True)


def test_interrupted_edit_does_not_commit_user_version() -> None:
    outcome = start_run(
        description="Interrupted edit test project.",
        provider=FakeProvider(),
        project_name=f"Interrupted edit {uuid.uuid4()}",
    )
    with session_scope() as session:
        stage = session.scalar(
            select(WorkflowStageExecution).where(
                WorkflowStageExecution.workflow_run_id == outcome.run_id,
                WorkflowStageExecution.stage_key == "PROJECT_ANALYSIS",
            )
        )
        assert stage is not None
        version = results_repo.current_version(session, stage)
        assert version is not None
        payload = dict(version.content["generated_result"])
        stage_id = stage.id

    provider = _BlockingProvider()
    errors: list[BaseException] = []

    def worker() -> None:
        from backend.app.services.lifecycle_service import edit_stage_result

        try:
            edit_stage_result(
                outcome.run_id,
                "PROJECT_ANALYSIS",
                payload,
                provider=provider,
                comment="interrupted edit",
            )
        except BaseException as error:  # noqa: BLE001 - thread boundary
            errors.append(error)

    thread = threading.Thread(target=worker)
    thread.start()
    assert provider.started.wait(20)
    with session_scope() as session:
        operation = session.scalar(
            select(BackgroundOperation)
            .where(
                BackgroundOperation.run_id == outcome.run_id,
                BackgroundOperation.status == "RUNNING",
            )
            .with_for_update()
        )
        assert operation is not None
        operation.lock_generation = operation.lock_generation + 1
    provider.release.set()
    thread.join(timeout=30)

    with session_scope() as session:
        run = session.get(WorkflowRun, outcome.run_id)
        assert run is not None and run.status == "COMPLETED"
        user_versions = session.scalar(
            select(func.count())
            .select_from(StageResultVersion)
            .where(
                StageResultVersion.stage_execution_id == stage_id,
                StageResultVersion.author_type == "USER",
            )
        )
        assert user_versions == 0
        stage = session.get(WorkflowStageExecution, stage_id)
        assert stage is not None and stage.execution_revision == 1
    assert errors and isinstance(errors[0], LeaseLost)


def _operation(operation_id: uuid.UUID) -> BackgroundOperation:
    with session_scope() as session:
        operation = operations_repo.get_operation(session, operation_id)
        assert operation is not None
        return operation


def test_repeated_user_version_with_same_operation_is_idempotent() -> None:
    outcome = start_run(
        description="Idempotent edit test project.",
        provider=FakeProvider(),
        project_name=f"Idempotent edit {uuid.uuid4()}",
    )
    with session_scope() as session:
        stage = session.scalar(
            select(WorkflowStageExecution).where(
                WorkflowStageExecution.workflow_run_id == outcome.run_id
            )
        )
        assert stage is not None
        stage_id = stage.id

    operation_id = enqueue_operation(
        run_id=outcome.run_id,
        operation_type="EDIT_STAGE",
        stage_key="PROJECT_ANALYSIS",
        expected_revision=2,
        log_queued=False,
    )
    with session_scope() as session:
        operation = operations_repo.get_operation(session, operation_id)
        assert operation is not None
        operation.status = "SUCCEEDED"

    with run_command_scope(outcome.run_id):
        with session_scope() as session:
            stage = session.get(WorkflowStageExecution, stage_id)
            assert stage is not None
            first = results_repo.save_user_version(
                session,
                stage_execution=stage,
                generated_result={},
                user_id=stage.workflow_run.started_by,
                comment="idempotent",
                source_operation_id=operation_id,
            )
            second = results_repo.save_user_version(
                session,
                stage_execution=stage,
                generated_result={},
                user_id=stage.workflow_run.started_by,
                comment="idempotent again",
                source_operation_id=operation_id,
            )
            assert first.id == second.id

    with session_scope() as session:
        count = session.scalar(
            select(func.count())
            .select_from(StageResultVersion)
            .where(
                StageResultVersion.source_operation_id == operation_id,
                StageResultVersion.author_type == "USER",
            )
        )
        assert count == 1


def test_old_result_persisted_does_not_match_new_attempt() -> None:
    run_id, operation_id = _make_run_and_operation()
    with session_scope() as session:
        operation = operations_repo.get_operation(session, operation_id)
        assert operation is not None
        operation.execution_attempt = 2
        events.log_event(
            session,
            run_id=run_id,
            event_type=events.RESULT_PERSISTED,
            metadata={
                "operation_id": str(operation_id),
                "execution_attempt": 1,
                "revision": 1,
            },
        )
        session.flush()
        assert not operations_repo.has_result_persisted(
            session,
            operation_id,
            execution_attempt=2,
            revision=2,
        )
        assert operations_repo.has_result_persisted(
            session,
            operation_id,
            execution_attempt=1,
            revision=1,
        )


# -- recovery of runs left RUNNING after lease loss ---------------------------


def _start_worker_and_lose_run_lease(run_id, operation_id):
    """Run a START_RUN operation, kill its run-lease backend mid-provider-call."""
    provider = _BlockingProvider()
    leases: list = []
    errors: list[BaseException] = []

    def action(lease):
        leases.append(lease)
        return resume_run(
            run_id,
            provider,
            operation_id=operation_id,
            run_lease=lease,
            execution_attempt=lease.execution_attempt or 1,
        )

    def worker() -> None:
        try:
            execute_operation_sync(operation_id, run_id, action)
        except BaseException as error:  # noqa: BLE001 - thread boundary
            errors.append(error)

    thread = threading.Thread(target=worker)
    thread.start()
    assert provider.started.wait(15)
    _terminate(leases[0])
    return thread, provider, errors


def _make_run_stale(run_id) -> None:
    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        assert run is not None
        run.heartbeat_at = datetime(2000, 1, 1, tzinfo=timezone.utc)


def _run_and_operation_state(run_id, operation_id):
    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        operation = operations_repo.get_operation(session, operation_id)
        assert run is not None and operation is not None
        return run.status, run.pause_reason, operation.status


def test_reconciler_recovers_run_left_running_after_lease_loss() -> None:
    run_id, operation_id = _make_run_and_operation()
    thread, provider, errors = _start_worker_and_lose_run_lease(run_id, operation_id)
    provider.release.set()
    thread.join(timeout=30)
    assert errors and isinstance(errors[0], LeaseLost)
    # The lost worker wrote nothing and left both rows RUNNING.
    assert _run_and_operation_state(run_id, operation_id)[0::2] == ("RUNNING", "RUNNING")
    assert _event_count(run_id, events.RESULT_PERSISTED) == 0
    _make_run_stale(run_id)

    manager = ExecutionManager(max_workers=1)
    try:
        manager.reconcile_once()  # one tick, no restart
    finally:
        manager.shutdown(wait_for=True)

    assert _event_count(run_id, events.RUN_RECOVERY_REQUIRED) == 1
    status, pause_reason, operation_status = _run_and_operation_state(
        run_id, operation_id
    )
    assert status == "PAUSED"
    assert pause_reason == "execution_interrupted"
    assert operation_status == "FAILED"
    with session_scope() as session:
        assert operations_repo.active_for_run(session, run_id) is None

    # Explicit resume completes the run once; no duplicated results.
    outcome = resume_run(run_id, FakeProvider())
    assert outcome.status == "COMPLETED"
    assert _event_count(run_id, events.RESULT_PERSISTED) == 7

    # The project accepts a new run once the old one is terminal.
    with session_scope() as session:
        old = session.get(WorkflowRun, run_id)
        assert old is not None
        from backend.app.db.repositories import runs as runs_repo

        runs_repo.create_run(
            session,
            project_id=old.project_id,
            started_by=old.started_by,
            description_id=old.project_description_id,
            approval_mode="AUTOMATIC",
            config_snapshot={},
        )


def test_recovery_waits_while_lost_worker_is_still_running() -> None:
    run_id, operation_id = _make_run_and_operation()
    thread, provider, errors = _start_worker_and_lose_run_lease(run_id, operation_id)
    _make_run_stale(run_id)
    manager = ExecutionManager(max_workers=1)
    try:
        # The old worker still holds its operation lease: nothing is recovered.
        manager.reconcile_once()
        assert _run_and_operation_state(run_id, operation_id)[0::2] == (
            "RUNNING",
            "RUNNING",
        )

        provider.release.set()
        thread.join(timeout=30)
        assert errors and isinstance(errors[0], LeaseLost)
        assert _event_count(run_id, events.RESULT_PERSISTED) == 0
        with session_scope() as session:
            assert session.scalar(
                select(func.count())
                .select_from(WorkflowStageExecution)
                .where(
                    WorkflowStageExecution.workflow_run_id == run_id,
                    WorkflowStageExecution.status == "COMPLETED",
                )
            ) == 0

        manager.reconcile_once()
    finally:
        manager.shutdown(wait_for=True)
    status, _reason, operation_status = _run_and_operation_state(run_id, operation_id)
    assert (status, operation_status) == ("PAUSED", "FAILED")


def test_concurrent_recovery_recovers_a_run_once() -> None:
    from backend.app.services.recovery_service import recover_interrupted_runs

    run_id, operation_id = _make_run_and_operation()
    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        operation = operations_repo.get_operation(session, operation_id)
        assert run is not None and operation is not None
        run.status = "RUNNING"
        run.started_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
        run.heartbeat_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
        operation.status = "RECOVERY_REQUIRED"

    barrier = threading.Barrier(4)
    results: list[list] = []
    lock = threading.Lock()

    def recover() -> None:
        barrier.wait(10)
        recovered = recover_interrupted_runs(stale_after_seconds=120)
        with lock:
            results.append(recovered)

    threads = [threading.Thread(target=recover) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sum(item.count(run_id) for item in results) == 1
    assert _event_count(run_id, "RUN_RECOVERED") == 1
    status, _reason, operation_status = _run_and_operation_state(run_id, operation_id)
    assert (status, operation_status) == ("PAUSED", "FAILED")
