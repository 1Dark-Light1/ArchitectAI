# ArchitectAI

**AI-powered system for selecting software technologies and designing software architectures.**

ArchitectAI is a system that helps developers transform an initial software project description into a structured technical proposal. It uses a Large Language Model (LLM) to analyze project requirements, recommend suitable technologies, design the software architecture, and prepare supporting technical documentation.

The system is designed to work with both simple project descriptions and more detailed specifications.

## Key Features

- **Project Analysis** — identifies project goals, requirements, constraints, assumptions, and missing information.
- **Technology Selection** — recommends technologies and explains their suitability for the project.
- **Architecture Design** — proposes a software architecture and describes its main components and interactions.
- **Database Design** — identifies entities, relationships, fields, constraints, and indexes.
- **API Design** — defines the structure and responsibilities of the application's API.
- **Security Analysis** — identifies potential security risks and proposes mitigation strategies.
- **Development Planning** — organizes implementation into development phases and tasks.
- **Structured LLM Workflow** — executes each stage through separate analysis, generation, and validation substages.
- **Context Management** — transfers relevant information between stages without repeatedly sending the entire conversation history.
- **Adaptive Token Management** — handles model context limits, incomplete responses, and generation retries.

## Workflow

ArchitectAI uses a sequential workflow consisting of seven main stages. Each stage contains three substages:

1. **Analysis** — examines the available project information and previous results.
2. **Generation** — produces the requested technical output.
3. **Validation** — checks the generated result for completeness, consistency, and alignment with requirements.

This results in 21 substages across the complete workflow.

### Workflow Stages

| Stage | Description |
|---|---|
| 1. Project Analysis | Analyzes the project description and identifies requirements, constraints, assumptions, and missing information. |
| 2. Technology Selection | Selects appropriate programming languages, frameworks, databases, and supporting tools. |
| 3. Architecture Design | Defines the architecture style, components, responsibilities, and communication between components. |
| 4. Database Design | Defines the database structure, entities, relationships, and integrity constraints. |
| 5. API Design | Describes API resources, endpoints, operations, and communication rules. |
| 6. Security Analysis | Identifies security risks and recommends appropriate protection mechanisms. |
| 7. Development Planning | Organizes the implementation process into phases and tasks. |

A stage is accepted only after its validation step passes. The results of completed stages are stored and used as context for dependent stages.

## Technology Stack

### Backend

- Python
- FastAPI, Uvicorn
- Pydantic 2, pydantic-settings
- OpenAI Python SDK, python-dotenv
- SQLAlchemy 2.x, Alembic
- PostgreSQL 18 (psycopg 3)
- Argon2 (argon2-cffi) for password hashing, PyJWT for access tokens

Minimum versions are listed in `requirements.txt` and `requirements-dev.txt`.

### Frontend

Versions are the ranges declared in `frontend/package.json`.

- React 19 and React DOM (`^19.3.1`), React Router 7 (`react-router-dom ^7.18.7`)
- TypeScript (`~7.0.2`), Vite 8 (`^8.4.0`)
- Tailwind CSS 4 (`^4.3.5`, `@tailwindcss/vite`)
- TanStack React Query 5 (`^5.108.7`)
- Recharts 3 (`^3.11.3`), `@xyflow/react` 13 (`^13.1.0`), `lucide-react`
- Tests and tooling: Vitest 4, Testing Library, jsdom, Playwright, oxlint

### AI Integration

ArchitectAI uses a cloud-based Large Language Model through an API instead of requiring a locally hosted model.

The model and API endpoint are configurable through environment variables. The integration uses a provider-neutral interface with an OpenAI-compatible API adapter.

### Data Validation and Workflow

- Pydantic models for structured data validation.
- A workflow engine responsible for stage execution and dependencies.
- Context management for passing relevant information between stages.
- Adaptive token budget management for handling model limitations.

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/1Dark-Light1/ArchitectAI.git
cd ArchitectAI
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it:

**Windows (PowerShell):**

```powershell
.venv\Scripts\Activate.ps1
```

**Windows (Git Bash):**

```bash
source .venv/Scripts/activate
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root directory:

Copy [.env.example](.env.example) to `.env` and fill in your own values. The
minimum for local work looks like this (all values below are placeholders):

```env
OPENAI_API_KEY=your_api_key
OPENAI_BASE_URL=https://api.openai.com/v1
LLM_MODEL=your_model_name
LLM_PROVIDER=openai
DATABASE_URL=postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_bd
TEST_DATABASE_URL=postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_test
E2E_DATABASE_URL=postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_e2e
```

`.env.example` contains the complete list (JWT, cookie, CSRF, workflow and
runtime settings). `LLM_PROVIDER=fake` selects the deterministic fake provider
that never calls a real model. `JWT_SECRET` is required when `ENV=production`.

The three databases are separate: `architectai_bd` is the working database,
`architectai_test` is used by pytest and `architectai_e2e` by browser E2E. The
test and E2E URLs must never point at the working database.

Replace the example API key with your own valid key.

The model and API endpoint can be changed through environment variables without modifying the workflow implementation.

**Important:** Never commit your `.env` file or expose your API key publicly.

### 5. Set up the database

ArchitectAI stores projects, workflow runs, results, the technology knowledge
base and LLM usage in PostgreSQL 18. The databases must exist before the
application or the tests use them.

Migrations are protected by `backend/app/db/migration_guard.py`. Alembic runs
only when all of these hold: the database is `architectai_test` or
`architectai_e2e`, the host is local, `ALLOW_TEST_MIGRATIONS=1`,
`MIGRATION_DB_NAME` matches the database, and the physically connected database
matches the URL. Therefore **`alembic upgrade head` and `alembic stamp` are
refused on the working database `architectai_bd`**; do not run them there and do
not bypass the guard.

For the test and E2E databases:

```powershell
# guarded runner (database must already be migrated once; see docs/verification.md)
python -m backend.scripts.migrate_stage1 --role test
python -m backend.scripts.migrate_stage1 --role e2e
```

`pytest` migrates `architectai_test` itself, and `backend/scripts/run_e2e_api.py`
creates and migrates `architectai_e2e`. The manual `alembic` form with the guard
variables, the migration list and the expected row counts are in
[docs/verification.md](docs/verification.md).

## Running the Application

### Persisted run (recommended)

Runs the complete seven-stage workflow and stores every step in PostgreSQL.

> **Warning: these commands write to the database in `DATABASE_URL`, even with
> the fake provider.** The fake provider only removes the LLM cost; it does not
> make a run safe for the working database. If `.env` points at
> `architectai_bd`, a plain `run_once` creates a demo user, project and run in
> your real data. For demos and experiments, point the shell at the test
> database first.

Safe demo on `architectai_test` (PowerShell; the process environment overrides
`.env` for this shell only, `.env` is not edited):

```powershell
$env:DATABASE_URL = "postgresql+psycopg://postgres:PASSWORD@127.0.0.1:5432/architectai_test"
$env:DATABASE_URL   # check the database name at the end of the URL before continuing
```

`architectai_test` must already exist and be migrated (the first `pytest` run
does that). The next `pytest` run truncates all application tables in
`architectai_test`, so demo rows created there are deleted.

```powershell
# deterministic fake provider, no API cost (writes to the database in DATABASE_URL)
python -m backend.app.cli.run_once "I want to build an e-commerce store for clothes"

# manual approval mode / save the full report
python -m backend.app.cli.run_once "..." --approval-mode MANUAL --json-out report.json
```

Real model (paid LLM calls **and** a database write):

```powershell
# 1) confirm the target database
$env:DATABASE_URL
# 2) only then run it
python -m backend.app.cli.run_once "I want to build an e-commerce store" --real
```

Before `--real`, make sure `DATABASE_URL` names the database you intend. It
uses the model configured in `.env`, so the run costs money and its rows are
stored in that database; do not run it against `architectai_bd` by accident.

The command prints the run ID, project ID, status, completed stages and token
totals. With `--approval-mode MANUAL` the run pauses after every stage.

> **Cost warning:** `--real` sends requests to the configured LLM provider and
> costs money. Without it the fake provider is used. The same applies to
> `manage resume --real`, to `backend/check_openai_connection.py` and to running
> the API with `LLM_PROVIDER=openai`.

### Run lifecycle (manual approval, resume, edit, recovery)

```powershell
# these commands also read and write the database in DATABASE_URL
# inspect a run (statuses, approval decisions, revisions, versions)
python -m backend.app.cli.manage status --run-id <RUN_ID>

# approve / reject a stage (rejection requires a comment)
python -m backend.app.cli.manage approve --run-id <RUN_ID> --stage PROJECT_ANALYSIS --comment "ok"
python -m backend.app.cli.manage reject  --run-id <RUN_ID> --stage TECHNOLOGY_SELECTION --comment "wrong stack"

# continue a paused run (explicit; approval does not auto-resume)
python -m backend.app.cli.manage resume --run-id <RUN_ID>

# edit a stage result (JSON payload); the result is re-validated and every
# downstream stage is invalidated
python -m backend.app.cli.manage edit --run-id <RUN_ID> --stage TECHNOLOGY_SELECTION --file payload.json --comment "use Vue"

# regenerate a rejected/failed stage and continue
python -m backend.app.cli.manage regenerate --run-id <RUN_ID> --stage TECHNOLOGY_SELECTION --resume

# recover runs interrupted by a backend crash, cancel an active run
python -m backend.app.cli.manage recover --stale-seconds 120
python -m backend.app.cli.manage cancel --run-id <RUN_ID>
```

## Frontend

The React client lives in `frontend/`. Start the API first (see below); the Vite
dev server proxies `/api` to `127.0.0.1:8000`.

```powershell
npm --prefix frontend install
npm --prefix frontend run dev      # dev server (Vite)
npm --prefix frontend test         # unit tests
npm --prefix frontend run lint     # oxlint
npm --prefix frontend run build    # type check + production build
```

`frontend/.env.example` documents `VITE_API_BASE_URL`.

## REST API

### Run the API

```powershell
pip install -r requirements.txt
uvicorn backend.app.main:app --reload --port 8000
```

The database schema must already be migrated (see "Set up the database"); the
API does not run migrations on startup.

- Swagger UI: <http://127.0.0.1:8000/docs>
- OpenAPI schema: <http://127.0.0.1:8000/openapi.json>
- Health check: <http://127.0.0.1:8000/health>

The API reads the same `.env` as the CLI. For tests and offline demos set
`LLM_PROVIDER=fake`; `JWT_SECRET` is required when `ENV=production` (a warning
fallback is used in development).

### Authentication

| Method | Path |
|---|---|
| POST | `/api/v1/auth/register` |
| POST | `/api/v1/auth/login` |
| POST | `/api/v1/auth/refresh` |
| POST | `/api/v1/auth/logout` |
| GET | `/api/v1/auth/me` |

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"password123"}'

TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"password123"}' \
  | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
```

Access tokens live 15 minutes; refresh tokens live 30 days, are stored hashed in
`auth.user_sessions` and rotate on every refresh.

### Browser sessions (cookie mode)

The React client keeps the access token in memory only. The refresh token is an
HttpOnly cookie (`Path=/api/v1/auth`, `SameSite=Lax`, `Secure` in production),
and a signed CSRF cookie (`architectai_csrf`) must be echoed in the
`X-CSRF-Token` header for cookie-authenticated refresh and logout. Origin is
validated for those requests, and it is mandatory when `ENV=production`.

In development the Vite proxy (`/api` → `127.0.0.1:8000`) keeps everything
same-origin and the cookie is not `Secure` because the dev server runs on HTTP.
Production must use HTTPS and serve the API on the same site (reverse proxy or
subdomains of one registrable domain). JSON body refresh tokens are accepted
only outside production.

For `app.example.com` + `api.example.com`, set `CSRF_COOKIE_DOMAIN=.example.com`
so the frontend can read the CSRF cookie, add the frontend origin to
`CORS_ORIGINS`, and use HTTPS. Cookie mode does not support unrelated
registrable domains; use a reverse proxy on one site for those.

### Projects

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/projects \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Online shop","description":"Store for clothes with a cart."}'

curl -s http://127.0.0.1:8000/api/v1/projects -H "Authorization: Bearer $TOKEN"
curl -s http://127.0.0.1:8000/api/v1/projects/<PROJECT_ID> -H "Authorization: Bearer $TOKEN"
curl -s -X PATCH http://127.0.0.1:8000/api/v1/projects/<PROJECT_ID> \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Renamed"}'
curl -s -X DELETE http://127.0.0.1:8000/api/v1/projects/<PROJECT_ID> \
  -H "Authorization: Bearer $TOKEN"
```

Deletion is a soft delete (`deleted_at`) and returns `409` while a run is active.

### Runs

```bash
# 202 Accepted; execution happens in the background.
# The Idempotency-Key header is required (400 idempotency_key_required without it);
# reusing a key with a different payload is rejected.
curl -s -X POST http://127.0.0.1:8000/api/v1/projects/<PROJECT_ID>/runs \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(python -c 'import uuid;print(uuid.uuid4())')" \
  -d '{"approval_mode":"MANUAL"}'

# list the runs of a project
curl -s http://127.0.0.1:8000/api/v1/projects/<PROJECT_ID>/runs -H "Authorization: Bearer $TOKEN"

# poll status, results and events
curl -s http://127.0.0.1:8000/api/v1/runs/<RUN_ID> -H "Authorization: Bearer $TOKEN"
curl -s http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/results -H "Authorization: Bearer $TOKEN"
curl -s http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/events -H "Authorization: Bearer $TOKEN"

# resume / cancel
curl -s -X POST http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/resume -H "Authorization: Bearer $TOKEN"
curl -s -X POST http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/cancel -H "Authorization: Bearer $TOKEN"
```

### Approval and stage results

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/stages/PROJECT_ANALYSIS/approve \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"comment":"requirements look complete"}'

curl -s -X POST http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/stages/TECHNOLOGY_SELECTION/reject \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"comment":"wrong stack"}'

curl -s http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/stages/TECHNOLOGY_SELECTION \
  -H "Authorization: Bearer $TOKEN"

# edit (202; re-validation runs in the background, downstream stages are invalidated)
curl -s -X PATCH http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/stages/TECHNOLOGY_SELECTION \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"payload":{...stage output...},"comment":"use Vue"}'

# regenerate a rejected/failed stage (202)
curl -s -X POST http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/stages/TECHNOLOGY_SELECTION/regenerate \
  -H "Authorization: Bearer $TOKEN"
```

### Substage history and statistics

Every stage has three substages (analysis, generation, validation) and every
attempt is stored. Attempt history includes statuses, timings, errors, usage and
optional raw model output; system prompts and hidden model reasoning are never
exposed.

```bash
# all attempts of one stage (add include_raw=true to include raw answers)
curl -s "http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/stages/TECHNOLOGY_SELECTION/substages" \
  -H "Authorization: Bearer $TOKEN"

# one attempt (defaults to the latest revision/attempt)
curl -s "http://127.0.0.1:8000/api/v1/runs/<RUN_ID>/stages/TECHNOLOGY_SELECTION/substages/VALIDATION?revision=1&attempt=1" \
  -H "Authorization: Bearer $TOKEN"

# aggregated statistics
curl -s "http://127.0.0.1:8000/api/v1/statistics/overview?range=30d" -H "Authorization: Bearer $TOKEN"
curl -s "http://127.0.0.1:8000/api/v1/statistics/timeseries?range=30d" -H "Authorization: Bearer $TOKEN"
curl -s "http://127.0.0.1:8000/api/v1/statistics/stages?range=30d" -H "Authorization: Bearer $TOKEN"
curl -s "http://127.0.0.1:8000/api/v1/statistics/models?range=30d" -H "Authorization: Bearer $TOKEN"
```

The `range` query parameter accepts `7d`, `30d` (default), `90d` or `all`; an
optional `project_id` limits the statistics to one of your projects.

Statistics distinguish **estimated** cost (derived from the local pricing
table), **actual** cost (never reported by the provider, always `unknown`), and
requests with no known price (for example `LLM_PROVIDER=fake`). Token summaries
distinguish actual token counts from estimated input tokens.

### System and admin

```bash
curl -s http://127.0.0.1:8000/api/v1/system/info -H "Authorization: Bearer $TOKEN"
curl -s http://127.0.0.1:8000/api/v1/admin/projects -H "Authorization: Bearer $ADMIN_TOKEN"
```

`/system/info` never returns secrets. Admin access requires the `ADMIN` role.

### Error format

All errors use one shape:

```json
{"error": {"code": "invalid_state", "message": "Explainable message."}}
```

Status codes: `400` bad request, `401` unauthenticated, `403` forbidden,
`404` not found (also used for other users' resources), `409` state conflict,
`422` validation error.

### Legacy console run (deprecated)

`python -m backend.project_workflow_v2` is the old interactive console entry
point. It is kept for reference only; use the persisted run above or the REST
API instead.

## Running Tests

### Backend

The suite uses an isolated PostgreSQL database (`TEST_DATABASE_URL`, which must
be `architectai_test`; unsafe or working databases are refused), applies Alembic
migrations once per session and truncates application tables between tests. The
tests default to the fake LLM provider (`LLM_PROVIDER=fake`), so they never call
a real model and cost nothing.

```powershell
pip install -r requirements-dev.txt
pytest -q backend
```

### Frontend

```powershell
npm --prefix frontend test       # vitest run
npm --prefix frontend run lint   # oxlint
npm --prefix frontend run build  # tsc -b + vite build (type check)
```

### Browser E2E

E2E scenarios run against the separate `architectai_e2e` database with the fake
provider. See [frontend/e2e/README.md](frontend/e2e/README.md).

## Token Management

ArchitectAI includes adaptive token budget management to handle different model and provider limitations.

The system:

- Maintains separate input and output budgets for workflow substages.
- Accounts for the configured model context window and provider limits.
- Detects incomplete model responses.
- Can retry incomplete generation requests with an increased output budget.
- Uses context reduction strategies when a prompt exceeds the available input budget.
- Records estimated and API-reported token usage separately.

For detailed configuration and implementation information, see [ADAPTIVE_BUDGETS.md](backend/ADAPTIVE_BUDGETS.md).

## Project Goal

ArchitectAI aims to simplify the early stages of software development by providing structured technical recommendations based on project requirements.

Instead of manually researching technologies and designing an architecture from scratch, developers can use the system to obtain an initial technical proposal that can be reviewed and refined before implementation.

---

**Author:** [1Dark-Light1 / Artem Knysh](https://github.com/1Dark-Light1)