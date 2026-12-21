# Phase 4 browser E2E

The E2E scenario runs against the dedicated `architectai_e2e` database. It
refuses to start if `E2E_DATABASE_URL` points at the working or pytest database.

From the repository root:

```powershell
# terminal 1: API on http://127.0.0.1:8000 (creates/migrates architectai_e2e)
.\.venv\Scripts\python.exe backend\scripts\run_e2e_api.py

# terminal 2: frontend on http://127.0.0.1:5173
npm --prefix frontend run dev -- --host 127.0.0.1

# terminal 3: run the scenario
playwright-cli open http://localhost:5173/login
playwright-cli run-code --filename=frontend/e2e/phase4-run-code.js
```

The scenario creates its own user and reports 13 completed steps. It never
runs against `architectai_bd` or `architectai_test`.

### Running beside a dev stack that already uses 8000/5173

`run_e2e_api.py` reads `E2E_API_PORT` (default 8000) and the Vite config reads
`API_PROXY_TARGET` (default `http://127.0.0.1:8000`). The scenarios use
`http://localhost:5173` as their base, so point a copy of them at the other port:

```powershell
$env:E2E_API_PORT = "8002"; $env:CORS_ORIGINS = "http://localhost:5175"
.\.venv\Scripts\python.exe backend\scripts\run_e2e_api.py
# second terminal (Vite refuses a second dev server per project without --bypass-lock)
$env:API_PROXY_TARGET = "http://127.0.0.1:8002"
npm --prefix frontend run dev -- --host localhost --port 5175 --strictPort --bypass-lock
```

## Phase 5A read-only workflow

`phase5a-run-code.js` seeds a completed automatic run and a paused manual run
through the real API, then verifies the read-only workflow UI. No run is started
through the UI in 5A.

```powershell
# terminal 1
.\.venv\Scripts\python.exe backend\scripts\run_e2e_api.py

# terminal 2
npm --prefix frontend run dev -- --host 127.0.0.1

# terminal 3
playwright-cli open http://localhost:5173/login
playwright-cli run-code --filename=frontend/e2e/phase5a-run-code.js
```

The script checks all seven stage result renderers, validation, substage
attempts, event history, usage, the not-found state and responsive layouts.

## Phase 5B workflow controls

`phase5b-run-code.js` creates a project through the UI, starts MANUAL and
AUTOMATIC runs, performs the full seven-stage MANUAL approve/resume cycle,
checks reject, cancel, active-run 409, hub polling, real renderer values and
responsive layouts. It uses `architectai_e2e` only.

```powershell
# terminal 1
.\.venv\Scripts\python.exe backend\scripts\run_e2e_api.py

# terminal 2
npm --prefix frontend run dev -- --host 127.0.0.1

# terminal 3
playwright-cli open http://localhost:5173/login
playwright-cli run-code --filename=frontend/e2e/phase5b-run-code.js
```

## Phase 5C result editing and recovery

`phase5c-run-code.js` rejects a MANUAL stage, verifies JSON/comment draft
preservation on a real 422, edits the result and polls through background
re-validation, checks the persisted `RESULT_REVALIDATED` event, the refreshed
Result content, the USER version and downstream invalidation, then regenerates
a rejected stage and polls through `regeneration_requested`/`RUNNING` to the
next actual state. It also verifies the backend 409/404 contracts and responsive
layouts. It uses `architectai_e2e` only.

```powershell
# terminal 1
.\.venv\Scripts\python.exe backend\scripts\run_e2e_api.py

# terminal 2
npm --prefix frontend run dev -- --host 127.0.0.1

# terminal 3
playwright-cli open http://localhost:5173/login
playwright-cli run-code --filename=frontend/e2e/phase5c-run-code.js
```



## Phase 6 Knowledge Base, Statistics and Architecture

Three separate scenarios, each creating its own users on `architectai_e2e` with
the fake provider. The Knowledge scenario needs the catalog in that database:

```powershell
.\.venv\Scripts\python.exe -m backend.scripts.import_knowledge_catalog --role e2e
```

- `phase6-knowledge-run-code.js`: real catalog counts, pagination, search,
  detail dialog with relations, no-match state, category filter, 401 without a
  token, 404 for an unknown slug, no overflow at 375/768 px (8 steps).
- `phase6-statistics-run-code.js`: seeds one completed automatic run, checks the
  KPI cards, charts, the 7-row stage table and the models table against the API,
  the range switch, and that statistics are per user (other user sees 0, foreign
  project 404, anonymous 401) (7 steps).
- `phase6-architecture-run-code.js`: empty state, component and ER diagrams
  drawn from the stored results (node/edge counts, selection details, indexes),
  the run page "Diagrams" link, and 404 for another user's results (8 steps).

```powershell
playwright-cli open http://localhost:5173/login
playwright-cli run-code --filename=frontend/e2e/phase6-knowledge-run-code.js
playwright-cli run-code --filename=frontend/e2e/phase6-statistics-run-code.js
playwright-cli run-code --filename=frontend/e2e/phase6-architecture-run-code.js
```
