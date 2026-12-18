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


