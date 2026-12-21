# Baseline A: sequential workflow without the Knowledge Base

First real (non-fake) end-to-end run of ArchitectAI. It is the control for the planned comparison with a
Stage 2 that uses the Knowledge Base (thesis, section 14: approach A and approach B).

## Configuration

| | |
|---|---|
| Date | 2026-12-19 |
| Run id | `f1d009bf-eb75-4b33-a740-b0c4ac0703ab` (status `COMPLETED`) |
| Database | `architectai_e2e` (never `architectai_bd`) |
| Provider / model | OpenAI / `gpt-6-luna` (value of `LLM_MODEL`, nothing changed in `.env`) |
| Modes | approval `MANUAL`, retention `EXPERIMENT` |
| Knowledge Base | not used by Stage 2 (the code does not read it yet) |
| Input | one sentence: "I want to create a web application for students where users can create events, register for events, communicate with organizers, receive notifications and manage their personal calendars." |
| Interaction | every stage was approved and the run resumed explicitly; no reject, edit or regenerate |

## Result

| Stage | Main content |
|---|---|
| 1 Project Analysis | 5 functional requirements; no non-functional requirements, integrations or business constraints |
| 2 Technology Selection | 4 categories: React/TypeScript/Vite, NestJS modular monolith, PostgreSQL, in-app notifications |
| 3 Architecture Design | 8 components, 11 connections |
| 4 Database Design | 6 entities, 31 fields, 9 relationships |
| 5 API Design | 10 endpoints (no event listing) |
| 6 Security Analysis | 7 risks, all derived from unresolved requirements |
| 7 Development Plan | 5 phases, 15 tasks, 53 person-days |

All 21 substages completed and passed the validation gate; 13 non-blocking findings, none blocking.
26 LLM requests, 196091 input and 39815 output tokens, estimated cost 0.0395166 USD. Five generation
attempts (stages 3 to 7) stopped at `max_output_tokens` and were retried by the engine (25.8% of the cost).
The first request of an earlier failed attempt (601 and 385 tokens, about 0.0002526 USD) was not persisted
and appears only in `docs/llm-spend.md`; the work block total is 0.0397692 USD of the 2 USD budget.

## Files

- `run_export.json`: run detail, results of the seven stages, 53 events, raw responses of every attempt,
  usage records, model, reproducibility data and known limitations.
- `run_export.json.sha256`: checksum. Verify with `Get-FileHash experiments/baseline_A/run_export.json -Algorithm SHA256`.
- `FINDINGS.md`: observations (Stage 5 gaps, cascade from Stage 1, output limit, process notes).
- `../../docs/llm-spend.md`: ledger with one row per real request.

## Reproducibility

The workflow definitions, prompts and token limits are the files at commit `070e243`
(`backend/workflow_definitions.py`, `workflow_engine.py`, `workflow_context.py`, `workflow_models.py`,
`workflow_pricing.py` are unchanged; their hashes are in `run_export.json`). Two repository fixes were made during
the baseline and are in commit `0817c52` (they were uncommitted while the run executed; the export says so).

## Limitations

A single run with a single one-sentence description: only qualitative conclusions are possible. The
comparison with approach B needs the same description (and more of them) and the same fixed Stage 1 to Stage 7
instructions.
