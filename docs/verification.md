# Backend verification — database layer

How to reproduce and verify everything that the persistence layer does.

## 1. Prerequisites

```env
# .env
DATABASE_URL=postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_bd
TEST_DATABASE_URL=postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_test
E2E_DATABASE_URL=postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_e2e
```

PostgreSQL 18 must be running (the schema uses `gen_random_uuid()` and JSONB).

The three databases are not interchangeable:

| Database | Purpose |
|---|---|
| `architectai_bd` | working database with real data; **never migrated by these commands** |
| `architectai_test` | pytest |
| `architectai_e2e` | browser E2E |

## 2. Create / upgrade the schema

Alembic is guarded by `backend/app/db/migration_guard.py`. A migration runs
only when **all** of the following hold:

- the target database is `architectai_test` or `architectai_e2e`;
- the host is local;
- `ALLOW_TEST_MIGRATIONS=1`;
- `MIGRATION_DB_NAME` equals the target database name;
- the physically connected database (`select current_database()`) matches the URL.

A plain `alembic upgrade head` or `alembic stamp` against `architectai_bd` is
refused by the guard. Do not run them there, and do not edit or bypass the guard.
If the working database needs a schema change, stop and decide it separately.

The recommended way to migrate a test or E2E database is the guarded runner. It
checks the database name before it calls Alembic. It reads
`public.alembic_version` first, so it only works on a database that was already
migrated; an empty test database is initialised by the first `pytest` run or by
the manual form below (`architectai_e2e` is created and migrated by
`run_e2e_api.py`):

```powershell
python -m backend.scripts.migrate_stage1 --role test   # architectai_test
python -m backend.scripts.migrate_stage1 --role e2e    # architectai_e2e
```

Equivalent manual form for the test database:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_test"
$env:ALLOW_TEST_MIGRATIONS = "1"
$env:MIGRATION_DB_NAME = "architectai_test"
alembic upgrade head
```

`pytest` sets these variables itself and migrates `architectai_test` once per
session. `backend/scripts/run_e2e_api.py` does the same for `architectai_e2e`.

Expected migrations:

| Revision | Content |
|---|---|
| `0001` | 8 schemas, 29 tables, all constraints and indexes (exact copy of the authored schema) |
| `0002` | engine alignment: run metadata, usage details, `validation_checks`, warnings/assumptions |
| `0003` | reference data: roles `ADMIN`/`USER`, default approval mode setting |
| `0004` | stage 2: manual approval, pause reasons, raw responses, artifact lifecycle |
| `0005` | background operation lifecycle, retry state and provider call checkpoints |
| `0006` | executor reliability hardening: fencing, attempts and checkpoints (test/E2E databases only) |

Model/schema drift check (should print "No new upgrade operations detected").
Use the same guard variables and the test database:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_test"
$env:ALLOW_TEST_MIGRATIONS = "1"
$env:MIGRATION_DB_NAME = "architectai_test"
alembic check
```

## 3. Run a workflow into the database

> **Warning: the fake provider does not make a run safe.** `run_once` and
> `manage` write projects, runs, results and usage rows into the database named
> by `DATABASE_URL`, with no migration-guard-style check. If `.env` points at
> `architectai_bd`, even a fake-provider demo run writes into the working
> database. Run the demo scenarios on `architectai_test` instead.

Point the shell at the test database first. The process environment takes
precedence over `.env` (pydantic-settings behaviour; not verified by running it
here), so `.env` is not edited:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_test"
```

`architectai_test` must exist and already be migrated (a first `pytest` run does
it, see section 2). Rows created this way are removed by the next `pytest` run,
which truncates all application tables.

```powershell
# deterministic fake provider, no API cost
python -m backend.app.cli.run_once "An online store for clothes" --project-name "Demo shop"

# manual approval mode is stored on the run
python -m backend.app.cli.run_once "..." --approval-mode MANUAL

# save the full report JSON
python -m backend.app.cli.run_once "..." --json-out report.json
```

Real provider:

```powershell
# paid LLM calls AND a database write: check both before running
python -m backend.app.cli.run_once "An online store for clothes" --real
```

`--real` costs money (it calls the model configured in `.env`) and it still
writes into whichever database `DATABASE_URL` selects. Before running it, print
`$env:DATABASE_URL` and confirm the database name is the one you intend; do not
run it against `architectai_bd` by accident.

The command prints `run_id`, `project_id`, status, completed stages and token totals.

## 4. SQL checks

Run these queries **only on `architectai_test`** (or `architectai_e2e`), after a
demo run from section 3 on that database. Do not run them against
`architectai_bd`: the expected row counts below describe a single fresh run in an
otherwise empty database, and the working database holds real data. Connect with
the test URL, for example:

```powershell
psql "postgresql://postgres:PASSWORD@127.0.0.1:5432/architectai_test"
```

The queries are read-only `SELECT`s. The run-specific query uses a psql
variable. `\set` is a psql meta command (not SQL), so it only works inside
`psql`; paste the `run_id` printed by `run_once`:

```sql
\set run_id '00000000-0000-0000-0000-000000000000'

-- latest run
SELECT status, approval_mode, started_at IS NOT NULL AS started,
       completed_at IS NOT NULL AS completed, error_message
FROM workflow.workflow_runs ORDER BY created_at DESC LIMIT 1;

-- stage pipeline
SELECT stage_key, execution_order, status, approval_status
FROM workflow.workflow_stage_executions
WHERE workflow_run_id = :'run_id' ORDER BY execution_order;

-- substages: 3 per stage = 21 rows
SELECT count(*) FROM workflow.workflow_substage_executions;

-- results and versions: 7 and 7
SELECT count(*) FROM results.stage_results;
SELECT version, jsonb_typeof(content), jsonb_array_length(warnings),
       jsonb_array_length(assumptions)
FROM results.stage_result_versions;

-- validation: 5 checks per stage = 35 rows
SELECT area, status, count(*) FROM results.validation_checks GROUP BY 1, 2;

-- artifacts: analysis + validation per stage = 14 rows
SELECT artifact_type, count(*) FROM workflow.workflow_artifacts GROUP BY 1;

-- usage: one row per LLM request, always linked to a substage
SELECT request_status, count(*), sum(input_tokens), sum(output_tokens),
       sum(estimated_cost)
FROM llm.llm_usage_records GROUP BY 1;
SELECT count(*) FROM llm.llm_usage_records WHERE substage_execution_id IS NULL;

-- timeline: 25 events for a completed run
SELECT event_type, count(*) FROM results.workflow_events GROUP BY 1;
```

Expected values for one successful seven-stage run (fake provider) in an empty
`architectai_test`:

| Table | Rows |
|---|---|
| `workflow.workflow_runs` | 1 |
| `workflow.workflow_stage_executions` | 7 |
| `workflow.workflow_substage_executions` | 21 |
| `results.stage_results` | 7 |
| `results.stage_result_versions` | 7 |
| `results.validation_checks` | 35 |
| `workflow.workflow_artifacts` | 14 |
| `llm.llm_usage_records` | 21 |
| `results.workflow_events` | 25 |

## 5. Tests

```powershell
pytest -q backend
```

`backend/tests/conftest.py` switches `DATABASE_URL` to `TEST_DATABASE_URL`
(`architectai_test`; it refuses unsafe or working databases), sets
`LLM_PROVIDER=fake` by default so no real LLM is called, sets the migration
guard variables, runs `alembic upgrade head` once per session and truncates all
application tables between tests. The `architectai_test` database must exist.

Frontend checks (from the repository root):

```powershell
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run build   # tsc -b + vite build: the type check
```

Browser E2E scenarios are described in [frontend/e2e/README.md](../frontend/e2e/README.md).

Covered:

- engine ↔ database enum mapping (`test_mapping.py`);
- full seven-stage persistence, row counts, substage/usage links
  (`test_run_persistence.py`);
- manual approval mode marks stages `PENDING`;
- a failed generation marks the run `FAILED` and keeps the completed prefix;
- one active run per project;
- project description versioning (v1 → v2).

## 6. Stage 2 — step-by-step execution, approval, recovery

### Run lifecycle commands

```powershell
python -m backend.app.cli.manage status   --run-id <RUN_ID>
python -m backend.app.cli.manage approve  --run-id <RUN_ID> --stage PROJECT_ANALYSIS --comment "ok"
python -m backend.app.cli.manage reject   --run-id <RUN_ID> --stage TECHNOLOGY_SELECTION --comment "redo"
python -m backend.app.cli.manage resume   --run-id <RUN_ID>
python -m backend.app.cli.manage edit     --run-id <RUN_ID> --stage TECHNOLOGY_SELECTION --file payload.json
python -m backend.app.cli.manage regenerate --run-id <RUN_ID> --stage TECHNOLOGY_SELECTION --resume
python -m backend.app.cli.manage recover  --stale-seconds 120
python -m backend.app.cli.manage cancel   --run-id <RUN_ID>
```

### State transitions

| Action | Run status | Stage status | Approval |
|---|---|---|---|
| MANUAL mode, stage passed | `NEEDS_REVIEW` (`approval_required`) | `COMPLETED` | `PENDING` |
| approve (explicit resume afterwards) | `NEEDS_REVIEW` → `RUNNING` | `COMPLETED` | `APPROVED` + `approved_version_id/by/at/comment` |
| reject | `PAUSED` (`stage_rejected`) | `COMPLETED` | `REJECTED` + comment, approved_* null |
| regenerate | `PAUSED` → `RUNNING` | `PENDING` → `COMPLETED` (revision + 1) | `PENDING` again |
| edit result | `PAUSED` (`result_edited`) or `NEEDS_REVIEW` in MANUAL | `COMPLETED` (new USER version) | MANUAL: `PENDING`, AUTOMATIC: `NOT_REQUIRED` |
| edit result | downstream | `INVALIDATED` + reason, revision + 1 | `NOT_REQUIRED` |
| stale `RUNNING` run found at backend startup (`recover_and_queue`) or by `manage recover` | `PAUSED`, `pause_reason = interrupted_after_restart`, event `RUN_RECOVERED` | not modified by recovery | unchanged |
| stale `RUNNING` run found by the periodic reconciler (for example after a worker lost its lease, no restart) | `PAUSED`, `pause_reason = execution_interrupted`, event `RUN_RECOVERED` | not modified by recovery | unchanged |
| cancel | `CANCELLED`, `pause_reason` cleared | not modified by `cancel_run` | unchanged |

### Expected database state after a MANUAL run paused on stage 1

| Table | Rows |
|---|---|
| `workflow_stage_executions` | 7 (`COMPLETED/PENDING` + 6 `PENDING`) |
| `workflow_substage_executions` | 3 |
| `results.stage_result_versions` | 1 |
| `workflow_artifacts` | 4 (analysis, generation, validation, recovery) |
| `results.validation_checks` | 5 |
| `llm.llm_usage_records` | 3 |
| `results.workflow_events` | 7 (`RUN_QUEUED`, `RUN_CREATED`, `RUN_STARTED`, `STAGE_STARTED`, `RESULT_PERSISTED`, `STAGE_COMPLETED`, `RUN_PAUSED`) |

After `approve` + `resume`: 2 stages completed; the approved stage keeps
`approval_status = APPROVED`.

After `edit` of stage 2 on a completed run: stage 2 gets version 2 with
`author_type = USER`, stages 3–7 become `INVALIDATED` with
`invalidation_reason = 'Upstream result edited at TECHNOLOGY_SELECTION'` and
`execution_revision = 2`; old `RECOVERY_CONTEXT` rows are `SUPERSEDED`, not
deleted. `resume` re-runs stages 3–7 and the run returns to `COMPLETED`.

### Crash recovery without duplicate paid requests

Every substage attempt is persisted as soon as the model answers:
`workflow_substage_executions.raw_response` + `raw_response_received_at` and the
usage row are written before parsing. If the backend dies afterwards, the run is
marked `PAUSED` by `recover_interrupted_runs` (advisory lock + heartbeat guard)
and `resume` replays the stored answers through a replay provider, so the
provider is called only for attempts that were never received.

`recover_interrupted_runs` handles runs in `RUNNING` whose heartbeat is older
than the stale threshold (`RECOVERY_STALE_SECONDS`, default 120). It is called
in three places, and the `pause_reason` differs:

| Caller | `pause_reason` |
|---|---|
| backend startup (`recover_and_queue`) | `interrupted_after_restart` |
| `manage recover` | `interrupted_after_restart` |
| execution manager reconciler tick (`reconcile_once`), including a run whose worker lost its lease (`LeaseLost`) | `execution_interrupted` |

A run is skipped when an operation of it is still `RUNNING` (the reconciler
decides that operation first) or when its run lock is held by a live executor
(`RunBusy`/`LeaseLost` are caught). A `RECOVERY_REQUIRED` `START_RUN`/`RESUME_RUN`
operation is closed as `FAILED` so an explicit `resume` can replay the stored
answers. Recovery only changes the run (`PAUSED`, `pause_reason`) and those
operations; it does not edit stage rows, and this document does not claim a
specific stage status after recovery beyond that (unverified).

### Ownership fencing (schema `0006`)

Every production workflow write runs inside one of three ownership scopes:

1. **Operation execution** — operation advisory lock, operation row
   `lock_generation`/`execution_attempt`, run advisory lock and run row
   `run_lock_generation`.
2. **Run command** — run advisory lock plus a fresh run generation for
   short-lived lifecycle commands such as approve/reject and crash recovery.
3. **Command lock** — a short-lived advisory command lease for run creation,
   operation enqueue and cancellation; cancellation additionally locks active
   operation rows and then the run row, increments the run generation and marks
   active operations `FAILED` before setting `CANCELLED`.

Fenced transactions use the lease connection and call
`assert_execution_owner` in the same transaction as the writes. It verifies:

- the relevant advisory lock is still held by this connection;
- `background_operations.lock_generation`, `execution_attempt` and `status`
  still match the claim (operation fences only);
- `workflow_runs.run_lock_generation` still matches the acquired generation;
- the run is not `CANCELLED`.

Rows are locked in `operation -> run -> stage` order. Cancel also uses
`operation -> run`; lifecycle commands take the run lock before touching a
stage. A stale worker receives `LeaseLost` and its transaction rolls back
without overwriting the new owner's state. `AdvisoryLease.release()` rolls back
any active transaction before unlocking, so release can never act as an
implicit commit.

Coverage lives in `backend/tests/test_fencing.py` and
`backend/tests/test_fencing_concurrency.py`:

- normal fenced write and connection identity;
- operation lease loss, run lease loss, both leases lost, PostgreSQL backend
  termination, stale `lock_generation`, stale `execution_attempt`;
- BaseException (`asyncio.CancelledError` and plain `BaseException`) rollback
  after flush;
- stale worker after ownership transfer, reconciler probe race, detached
  `_on_done` callback vs new owner;
- cancellation during a provider call;
- lifecycle command vs worker lock ordering;
- two simultaneous claims and two independent managers;
- repeated edit operation identity and stale `RESULT_PERSISTED` classification;
- one fenced transaction covering runs, operations, stages, substages,
  results/versions, validation, usage, artifacts (including recovery context),
  events and audit logs.

`test_orm_metadata_matches_0006_schema` compares the SQLAlchemy metadata with
the migrated schema using `compare_metadata` (including schemas, types and
server defaults); it must report no autogenerate diff. Downgrade/upgrade
rehearsal and legacy backfill are opt-in:

```powershell
$env:RUN_MIGRATION_0006_REHEARSAL = "1"
pytest -q backend/tests/test_migration_0006.py
```

