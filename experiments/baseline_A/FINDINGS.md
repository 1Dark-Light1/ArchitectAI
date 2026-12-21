# Baseline A: findings fixed before continuing (no KB, no manual intervention)

Run `f1d009bf-eb75-4b33-a740-b0c4ac0703ab` on `architectai_e2e`, `MANUAL` + `EXPERIMENT`, model `gpt-6-luna`.
Stages 1-5 are kept exactly as generated. Nothing has been edited, rejected or regenerated.

## Stage 5 (API Design): findings

1. **Internal contradiction.** `DELETE /calendar-entries/{id}` returns `204 No Content` but declares a response
   body (`{"message": "Entry deleted"}`). The validator reported it as `contradiction`, `non_blocking`, so the gate passed it.
2. **Incomplete API for the main scenario.** No `GET /events` (list/read events), so a user has no way to learn the
   `event_id` that `POST /events/{event_id}/registrations` needs. Also missing: cancel registration, account creation, login.
3. **Authentication is required everywhere but its mechanism is unspecified** (stated in every endpoint). Stage 6 had to deal with it.

## Cascade (verbatim evidence)

- Stage 1 `purpose`: "Help students **discover** and participate in events ..." (the description never mentions discovery).
- Stage 1 validation: `requirement_mismatch`, `non_blocking`: "The purpose includes helping students discover events, a capability not explicitly requested in the source description."
- Stage 3 `web-client`: "... Event discovery is not included as an assumed requirement."
- Stage 5 `style`: "... No event-discovery endpoint is included."; unresolved assumption: "Event discovery is not an explicit requirement and is not included as a required API capability."
- Effect: a small invention in Stage 1, flagged by the validator, was over-corrected by later stages into a functional gap in Stage 5.

## Output limit (systematic)

The generation substage hit `max_output_tokens` on its first attempt in four consecutive stages (3, 4, 5, 6) and was
retried by the engine with a doubled limit; the retry succeeded each time.

| Stage | Cap on attempt 1 | Cost of the wasted attempt (USD) |
|---|---|---|
| 3 ARCHITECTURE_DESIGN | 2000 | 0.0014096 |
| 4 DATABASE_DESIGN | 2200 | 0.0017182 |
| 5 API_DESIGN | 2400 | 0.0019944 |
| 6 SECURITY_ANALYSIS | 2200 | 0.0022235 |
| total | | 0.0073457 (about 25% of the run cost 0.0297165) |

To evaluate after the baseline: a higher initial generation budget or adaptive growth (applies equally to both arms).

## Earlier observations kept for the comparison

- Stage 1: `non_functional_requirements`, `external_integrations`, `business_constraints` are empty. The description is one sentence
  and the prompt says not to invent; the schema and the gate allow empty lists. A non-blocking `requirement_mismatch` on "discover".
- Stage 2: only 4 technology categories; no authentication/security, testing, hosting, DevOps or calendar technology.
- Stage 4: `users` has only `id` and `created_at` (identity fields not specified upstream).
- Stage 6 (SECURITY_ANALYSIS, generated before the review pause): 7 risks, all derived from unresolved requirements
  (authentication, authorization, privacy, validation, notifications content, monitoring, HTTP baseline). It does not mention the
  missing event listing, registration cancel, login endpoints or the DELETE/204 contradiction.

## Process notes

- Retry budget of the scenario (max 2) is used up; two product bugs were fixed on the way (default LLM configuration per model,
  `token_count_method` length), both with regression tests.
- The conversation was rewound after the Stage 5 report; the database was not. Stage 5 was approved and Stage 6 ran
  (20:18:34-20:19:03) before the rewind. The four Stage 6 requests were added to `docs/llm-spend.md` afterwards.

## Final result of the run

- Run `f1d009bf-eb75-4b33-a740-b0c4ac0703ab` is `COMPLETED`: 7 stages, 21 substages, all stages approved one by one (MANUAL).
- 26 requests, 196091 input / 39815 output tokens, estimated cost $0.0395166; with the first call of the failed attempt
  (not persisted, $0.0002526) the block total is $0.0397692 of $2.00.
- 5 generation attempts hit `max_output_tokens` (stages 3-7) and cost $0.0101787 (25.8% of the run cost).
- 13 validation findings, all `WARNING` / non-blocking; no blocking finding.
- Full export: `run_export.json` (+ `run_export.json.sha256`) in this folder.
- Wall-clock of the run (including waiting for approvals): about 105 minutes; model time is a few minutes.
