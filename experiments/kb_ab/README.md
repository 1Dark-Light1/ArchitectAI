# KB A/B experiment: Technology Selection (Stage 2 only)

Six isolated executions of Stage 2 from the same approved Stage 1 result of Baseline A (`stage1_input.json`), model `gpt-6-luna`, default settings, database `architectai_e2e` (read-only). Order: A1 B1 A2 B2 A3 B3.

- **A** = `baseline`: Stage 2 as it was in Baseline A (generation limit 3200 output tokens, no catalog).
- **B** = `retrieval`: one frozen snapshot of `kb-retrieval-2` (`snapshot_v2.json`, sha256 `fcf29a40a99c0e5776c3656538256e28c40c3f10022b74eb3bbbebee50998fb7`, 23 entries), Knowledge Base mode (generation limit 4000, `source` / `kb_slug` output fields).

Files: `runs/<label>.json` (snapshot reference and hash, retrieval version, every attempt with its raw response and usage record, stage result, validation findings, retries), `summary.csv`, `usage.csv` (one row per provider request), `technologies.csv`, `findings.csv`, `blind_pack.md` + `blind_key.json` (shuffled, KB-only fields removed; do not open the key before scoring).

`runs/B3_failed_attempt1.json` is the first B3 attempt: analysis and generation succeeded, validation failed with a provider "Connection error." (network reachable, no response, no tokens reported). B3 was run again once (retry 1 of 2); `runs/B3.json` is that retry. The failed attempt's two billed requests are in the ledger.

Cost and tokens come from provider-reported usage at 0.10 / 0.50 USD per million input / output tokens; nothing was written to `experiment_*` tables.
