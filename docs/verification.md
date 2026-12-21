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
refused by the guard. Do not edit or bypass the guard.

The working database migrates only through its own explicit opt-in, a decision
the owner makes separately. `architectai_bd` was confirmed at revision 0010 on
2026-12-20 after a separately authorized primary migration from 0004, using the
primary opt-in described in this section (backup first):

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -h 127.0.0.1 -U postgres -d architectai_bd -Fc -f database\backups\architectai_bd_<timestamp>.dump
$env:ALLOW_PRIMARY_MIGRATION = "1"
$env:MIGRATION_DB_NAME = "architectai_bd"
$env:PRIMARY_BACKUP_PATH = "<absolute path of that .dump>"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m backend.scripts.import_knowledge_catalog --role primary
```

The guard (and migration 0006's own database check) then requires all of:
`ALLOW_PRIMARY_MIGRATION=1`, `MIGRATION_DB_NAME=architectai_bd`, a
`PRIMARY_BACKUP_PATH` file that starts with the `pg_dump` custom-format header,
a local host, and `current_database()` equal to `architectai_bd`.
`ALLOW_TEST_MIGRATIONS` never unlocks the working database, and the primary
opt-in never unlocks the test databases (`backend/tests/test_migration_guard.py`).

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

Expected migrations. Every revision goes through the same guard: test and E2E databases by the guarded runner, the working database only through its own opt-in above. A read-only `select version_num from public.alembic_version` on `architectai_bd` returned `0010` on 2026-12-21.

| Revision | Content |
|---|---|
| `0001` | 8 schemas, 29 tables, all constraints and indexes (exact copy of the authored schema) |
| `0002` | engine alignment: run metadata, usage details, `validation_checks`, warnings/assumptions |
| `0003` | reference data: roles `ADMIN`/`USER`, default approval mode setting |
| `0004` | stage 2: manual approval, pause reasons, raw responses, artifact lifecycle |
| `0005` | background operation lifecycle, retry state and provider call checkpoints |
| `0006` | executor reliability hardening: fencing, attempts and checkpoints |
| `0007` | Knowledge Base catalog: provenance, aliases, full-text search, unique name per category |
| `0008` | Knowledge Base ownership marker `managed_by` (`SEED` / `MANUAL`) |
| `0009` | Knowledge Base seed guard triggers: manual edits never stay `SEED` |
| `0010` | `knowledge_mode` on runs and `workflow.retrieval_snapshots` |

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

These counts describe the documented successful fake-provider scenario, not every
possible workflow execution.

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

`test_orm_metadata_matches_head_schema` compares the SQLAlchemy metadata with
the migrated schema using `compare_metadata` (including schemas, types and
server defaults); it must report no autogenerate diff. Downgrade/upgrade
rehearsal and legacy backfill are opt-in:

```powershell
$env:RUN_MIGRATION_0006_REHEARSAL = "1"
pytest -q backend/tests/test_migration_0006.py
```


## 7. Knowledge Base catalog (revisions 0007, 0008 and 0009)

Revision `0009` installs the ownership guard triggers described below; it adds
no columns. Its downgrade needs `ALLOW_DESTRUCTIVE_DOWNGRADE=1` because it
removes that protection.

Revision `0008` adds `managed_by` (`SEED` or `MANUAL`, default `MANUAL`) to
`knowledge_base.technologies` and `technology_relations`; see the importer
rules below. Rows that exist when it is applied become `MANUAL`, so they are
never assumed to be seed-owned.

Revision `0007` adds provenance (`source_url`, `last_verified_at`,
`info_status`), `aliases`, a generated English `search_vector` (GIN index) and a
case-insensitive unique name per category to `knowledge_base.technologies`,
plus provenance columns on versions, documentation and relations. Like every
revision it goes through the migration guard: `architectai_test` and
`architectai_e2e` normally, `architectai_bd` only through the primary opt-in and
a separate decision of the owner. Before any DDL it checks the PostgreSQL version and refuses, with a
clear message, to run when a category already holds technologies whose names
differ only by case. Lock and statement timeouts are set for the transaction
(`MIGRATION_LOCK_TIMEOUT`, `MIGRATION_STATEMENT_TIMEOUT`). Its downgrade needs
`ALLOW_DESTRUCTIVE_DOWNGRADE=1` because it drops the provenance columns.

Read API (any signed-in user; there are no write endpoints yet):
`GET /api/v1/knowledge/categories`, `/technology-types`, `/technologies`
(`q`, `category_id`, `technology_type`, `development_complexity`,
`info_status`, `limit` 1..100, `offset`) and `/technologies/{slug}`.

The seed catalog is `backend/app/db/seed/knowledge_catalog.json`
(10 categories, 50 technologies, 43 relations). Qualitative fields (description,
advantages, disadvantages, limitations) were drafted by the author, so every
record is `DRAFT`. Provenance rules:

- Licenses and latest versions come from the project's GitHub repository
  (`license` API field, `releases/latest`) as of 2026-12-18; a version entry
  carries that release page as `source_url`. Where the source gave no clear
  value (for example `NOASSERTION` licenses, or no semantic-version tag) the
  field is empty.
- A documentation entry's `last_verified_at` means only that the URL was
  reachable on that date; two links (MySQL, JUnit) did not answer and have no
  date. It does not mean the page content was reviewed.
- A technology's own `last_verified_at` is reserved for human review: the
  catalog validator rejects it on any record that is not `VERIFIED`.
- Relations (alternative, compatible, requires) are the author's assessment
  and carry no `source_url`; they are not backed by a cited source yet.
- Performance, scalability and hardware fields are supported by the catalog
  format but are not populated, and `features` is empty: there is no verified
  source for them yet.

Import it into a test or E2E database only; the target is chosen with `--role`
and resolved from `TEST_DATABASE_URL` / `E2E_DATABASE_URL`:

```powershell
python -m backend.scripts.import_knowledge_catalog --role e2e
```

The importer is a single transaction. It validates the URL (allowed database
name, local host) before connecting and checks the physical database name
afterwards. Ownership is explicit through `managed_by`:

- It creates rows as `SEED`. Later runs update a technology only if it is still
  `SEED` and still `DRAFT`, and only when a field really differs (an unchanged
  re-import changes nothing, not even `updated_at`).
- `MANUAL` rows are skipped (`technologies_skipped_manual`), and so are `SEED`
  rows a reviewer moved to `VERIFIED`, `NEEDS_REVIEW` or `DEPRECATED`
  (`technologies_skipped_reviewed`). Versions and documentation of a skipped
  technology are not touched either.
- Relations are synchronized only when the relation row itself is `SEED`;
  a `MANUAL` relation with the same key is counted in `relations_skipped_manual`.
- Nothing is deleted or deactivated. `SEED` technologies or relations that are
  no longer in the file are only listed in the summary
  (`seed_technologies_not_in_catalog`, `seed_relations_not_in_catalog`); retiring
  them is a human decision.
- Ownership is enforced by database triggers (revision 0009), so it holds for
  every writer: the future admin API, SQL and scripts. A row that is created or
  changed outside the importer cannot be or stay `SEED` (a change of the row
  itself, apart from `updated_at`, flips `SEED` to `MANUAL`), and any insert,
  update or delete of a technology's version or documentation row hands that
  technology to `MANUAL`, so the importer stops synchronizing it and never
  demotes a person's recommended version or retitles their document. Versions
  and documentation have no marker of their own: a `SEED` technology owns all
  of its versions and documents. The importer opens a transaction-local bypass
  (`knowledge_base.seed_import`) for its own writes. This prevents accidents; it
  is not a security boundary, because any database user can set that variable.
  Changing a row from `MANUAL` to `SEED` is allowed and is the deliberate way
  to give it back to the seed. The admin API needs no special code, only it must
  never set that variable; reload an ORM object after an edit to see the flip.
- The bypass is private to the importer's transaction: other connections never
  see it, and it is closed when the import ends or fails.
- Deleting a `SEED` technology or relation does not stick: the next import
  creates it again (there is no tombstone). To keep it removed, set
  `is_active = false` on the technology (the edit hands it to `MANUAL`) or
  remove it from the seed file.
- Rows edited before revision 0009 was applied were not tracked: set them to
  `MANUAL` by hand if they were changed.
- Contradictory relations (`COMPATIBLE_WITH` and `INCOMPATIBLE_WITH` for the
  same pair, in either direction) are reported in `relation_conflicts` and as
  `WARNING` lines on stderr. Neither side is changed or removed. A seed file
  that contradicts itself is rejected. Other combinations (for example
  `REQUIRES` with `INCOMPATIBLE_WITH`) are not checked.

`performance_info`, `scalability_info` and `hardware_requirements` are stored
as JSON objects (database CHECK constraints), accepted by the catalog format,
and returned by `GET /technologies/{slug}`. The seed leaves them empty on
purpose: no verified source has been collected for them.

A technology belongs to exactly one category. Cross-category discovery (for
example Kotlin for Android, filed under Programming Languages) works through
full-text search over use cases, which `test_cross_category_technologies_are_found_by_search`
covers. A many-to-many category table can be added later without changing
existing tables if retrieval proves it necessary.

Tests: `backend/tests/test_knowledge_catalog.py` (schema rules, seed file,
importer, seed-script guard, read API) and `backend/tests/test_migration_0007.py`
`test_migration_0008.py` and `test_migration_0009.py` (guards, preflight, downgrade/upgrade round trips
on `architectai_test`). `test_stage1_e2e_schema_readonly` skips, after checking
the 0006 schema, when `architectai_e2e` is behind head; its owner migrates it
with `python -m backend.scripts.migrate_stage1 --role e2e`.
Migration tests compare against the newest revision (`head_revision` in `backend/tests/migration_helpers.py`), not a
hard-coded one; `test_0006_downgrade_guard_itself_requires_maintenance_mode`
checks the 0006 guard directly, because a downgrade from head now hits the
newest revision's guard first. The opt-in rehearsal tests return the database
to head when they finish.

## 8. Knowledge Base in Technology Selection (revision 0010)

A run has a `knowledge_mode`: `baseline` (default, no catalog), `retrieval` (entries chosen by the retrieval algorithm, see "Retrieval v2" below; `kb-retrieval-2` is the default, `kb-retrieval-1` is the older one and is still selectable) or `full_catalog` (every usable entry, compact, as a control). Start one with `knowledge_mode` in `POST /api/v1/projects/{id}/runs` or the "Knowledge base" field of the start dialog; the CLI helper `start_run(..., knowledge_mode=...)` accepts it too.

- **Baseline is untouched.** It never queries the catalog, and its Technology Selection prompts are byte-identical to the ones built before this feature (`test_baseline_stage2_prompts_are_unchanged_by_the_knowledge_feature` pins their SHA-256). The `source` and `kb_slug` output fields are hidden from the baseline schema.
- **Snapshot.** The first time Technology Selection runs, the context is stored in `workflow.retrieval_snapshots` (full JSON, SHA-256, algorithm version, catalog fingerprint). Regeneration, recovery and replay reuse it even if the catalog changed. Editing an earlier stage invalidates Technology Selection and retires the snapshot (the row stays as history); the next execution retrieves again. Rows cannot be updated except to mark them superseded. `GET /api/v1/runs/{id}/knowledge-snapshot` returns them.
- **Gate.** The validation gate is unchanged. Deterministic checks add findings to the review: a `kb_slug` that is not in the snapshot, or any Knowledge Base claim in a baseline run, is blocking; a missing `source` or a name that does not match the cited entry is not. A result with `source=knowledge_base` must name a `kb_slug`.
- **Limits.** The Technology Selection generation limit is 4000 output tokens in Knowledge Base runs and stays 3200 in baseline runs. The retrieval block is trimmed by token count (see Retrieval v2); trimming is recorded in the snapshot (`truncated`), as are the coverage gaps.
- **Database.** Revision 0010 is applied to `architectai_test` and `architectai_e2e` by the guarded runner (`python -m backend.scripts.migrate_stage1 --role e2e`). `architectai_bd` was confirmed at revision 0010 on 2026-12-20 after a separately authorized primary migration from 0004, using the primary opt-in described in section 2 (backup first). Its downgrade deletes snapshots and needs `ALLOW_DESTRUCTIVE_DOWNGRADE=1`.

Checks: `pytest -q backend/tests/test_knowledge_retrieval.py backend/tests/test_knowledge_retrieval_v2.py backend/tests/test_migration_0010.py backend/tests/test_knowledge_workflow.py`.

## 9. Retrieval v2 (`kb-retrieval-2`)

The algorithm, the reasons v1 missed `nestjs`, `spring-boot` and `typescript`, the measured results and the token table are in [retrieval-v2.md](retrieval-v2.md). What to verify:

- Selection comes from facets derived from the Stage 1 result, never from a technology name hard-coded in the algorithm; `test_knowledge_retrieval_v2.py` runs it on the cases in `backend/tests/fixtures/` (`control_web_analysis.json`, the Stage 1 result of Baseline A, and `retrieval_cases.json`): a mobile and ML app, a containerised REST API platform, a "Django and PostgreSQL" portal, and an idiom ("go live next spring") that must not select `go`, `nextjs` or `spring-boot`. It also checks that the order of the input and of the alphabet does not change the selection.
- `kb-retrieval-1` is still selectable (`retrieve(..., algorithm="kb-retrieval-1")`) and its behaviour is pinned by tests; a stored snapshot keeps the algorithm version, parameters and hash it was created with.
- Coverage gaps in the snapshot: `no_active_entries`, `category_not_in_catalog`, `no_category_rule`, `no_relevant_match`, `weak_match`, `underspecified_input`.
- Trimming uses the tokenizer of `LLM_MODEL`; for a model with no exact tokenizer it falls back to `tiktoken o200k_base` and says so in the label (`tiktoken-o200k_base-approximation:<model>`). The token table in `retrieval-v2.md` is computed, not billed: only its baseline row is provider-reported.
- Known limit: with 3 to 8 entries per category and no performance data, v2 mostly selects categories and reports `weak_match`; it does not rank within a category.

## 10. Experiments and the LLM ledger

Real calls are allowed only within the budget in `CLAUDE.md` and are logged one row per request in [llm-spend.md](llm-spend.md). Nothing here is run by `pytest`.

| Experiment | Files | Database | Cost |
|---|---|---|---|
| Baseline A: one real 7-stage run, no catalog, manual approval | `experiments/baseline_A/` (`run_export.json`, `run_export.json.sha256`, `FINDINGS.md`) | `architectai_e2e` | about 0.0398 USD |
| KB A/B: Stage 2 only, A1 B1 A2 B2 A3 B3 | `experiments/kb_ab/` | read-only on `architectai_e2e` | about 0.0219 USD |
| Primary database acceptance run (one real 7-stage run, `retrieval`, manual approval) | rows in `llm-spend.md` | `architectai_bd`, authorized for that block only | about 0.0585 USD |

Verify the baseline export:

```powershell
Get-FileHash experiments/baseline_A/run_export.json -Algorithm SHA256
Get-Content experiments/baseline_A/run_export.json.sha256
```

The A/B script is `backend/scripts/run_stage2_experiment.py`:

```powershell
python -m backend.scripts.run_stage2_experiment preflight
python -m backend.scripts.run_stage2_experiment run --provider fake --out <dir>   # no cost
python -m backend.scripts.run_stage2_experiment export
```

`run --provider real` is refused unless `--confirm-real` is given, the database is `architectai_e2e` or `architectai_test` and the cost guards allow it; it costs money, so do not run it without an estimate and the budget check. The six runs share one frozen snapshot (`snapshot_v2.json`, 23 entries, SHA-256 `fcf29a40...`). All six passed validation with no blocking finding; retrieval runs used about 19.5k input tokens against about 8k for baseline. `summary.csv` and `usage.csv` carry the per-run numbers, `blind_pack.md` is the shuffled material for scoring output quality and `blind_key.json` is its key (do not open it before scoring). `B3_failed_attempt1.json` is a provider "Connection error." in validation; `B3.json` is its single retry. No quality conclusion is drawn from six runs of one description.

## 11. Web interface: Knowledge Base, Architecture, Statistics, Settings

Automated checks (from the repository root):

```powershell
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run build
```

Unit tests cover the Knowledge Base page (`KnowledgeBasePage.test.tsx`), the snapshot card (`KnowledgeSnapshotCard.test.tsx`), the model behind the Architecture and ER diagrams (`diagramModel.test.ts`) and the start dialog (`StartRunModal.test.tsx`). The Statistics page and the rendered diagrams are covered only by the browser scenarios below. The Settings page has no browser scenario and no page test; only its API is tested.

Browser scenarios run on `architectai_e2e` with the fake provider (`frontend/e2e/README.md`, phase 6):

| Scenario | What it checks |
|---|---|
| `phase6-knowledge-run-code.js` | catalog counts, pagination, search, detail dialog with relations, no-match state, category filter, 401 without a token, 404 for an unknown slug, no overflow at 375 and 768 px |
| `phase6-statistics-run-code.js` | KPI cards, charts, the 7-row stage table and the models table against the API, the range switch, per-user isolation (other user sees 0, foreign project 404, anonymous 401) |
| `phase6-architecture-run-code.js` | empty state, component and ER diagrams from stored results (node and edge counts, selection details, indexes), the run page "Diagrams" link, 404 for another user's results |

The Settings page reads `GET /api/v1/system/info`; `test_api_system.py` checks that it hides secrets and that `database_revision` equals the head revision. The start-run dialog sends `knowledge_mode` and uses the server `APPROVAL_MODE` as its default approval mode.
