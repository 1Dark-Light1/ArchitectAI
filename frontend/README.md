# ArchitectAI — Frontend

React 19 + TypeScript + Vite 9 + Tailwind CSS 4 application for ArchitectAI.

## Commands

```bash
npm install
npm run dev      # http://localhost:5173
npm run build    # type-check + production build
npm run lint     # oxlint
npm run preview
```

The development server proxies `/api` and `/health` to the FastAPI backend at
`http://127.0.0.1:8000` (see `vite.config.ts`).

## Status

Phase 3: authentication is connected. Sessions use an in-memory access token
and a rotating HttpOnly refresh cookie with a signed CSRF double-submit token.
Login, registration, session restoration on reload, single-flight token refresh,
logout and route guards are implemented.

Phase 4: project list, project CRUD, search/filtering, project detail and run
history are connected to the real API.

Phase 5A: the workflow hub and run detail are implemented as a read-only view
of persisted runs. All seven stage result renderers, validation reports,
substage attempts, events, versions and usage are displayed.

Phase 5B: workflow controls are connected: start a run, resume, cancel and
manual stage approval/rejection. MANUAL runs require an explicit approve +
resume for every stage, including the final stage.

Phase 5C: completed stage results can be edited and rejected/failed stages
regenerated. Background edit/regenerate operations use a persisted per-stage
guard, completion events/run states, result refresh after settlement and a
10-minute safety deadline. The guard synchronizes tabs in the same browser via
`localStorage`. It is not a backend lock: another browser, device or direct API
client can still start a conflicting operation. The API remains the final
authority and returns `409 invalid_state` where appropriate.

Architecture canvas (Phase 6), statistics (Phase 7) and settings data beyond the
account card (Phase 8) remain placeholders. The previous static prototype is
preserved in `../frontend-legacy/`.
