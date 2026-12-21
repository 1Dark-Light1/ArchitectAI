# Real LLM spend ledger

Budget: max $2 per work block (see "LLM cost" in `CLAUDE.md`). The user starts a new block.
Log every real call. Read the running total before any real call.

## Block: Baseline A: sequential workflow without KB (architectai_e2e), started 2026-12-19

| Date | Purpose | Model | Input tokens | Output tokens | Cost (USD, actual/approx.) | Running total |
|------|---------|-------|--------------|---------------|----------------------------|---------------|
| 2026-12-19 | Baseline A, run d65475e1: Stage 1 PROJECT_ANALYSIS / analysis, attempt 1. The call succeeded; its usage row failed to persist (token_count_method longer than varchar(30), fixed afterwards). Tokens and cost taken from the failure log. | gpt-6-luna | 601 | 385 | approx. 0.0002526 | 0.0002526 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 1 PROJECT_ANALYSIS / analysis, attempt 1 | gpt-6-luna | 601 | 261 | approx. 0.0001906 | 0.0004432 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 1 PROJECT_ANALYSIS / generation, attempt 1 | gpt-6-luna | 977 | 736 | approx. 0.0004657 | 0.0009089 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 1 PROJECT_ANALYSIS / validation, attempt 1 | gpt-6-luna | 2038 | 805 | approx. 0.0006063 | 0.0015152 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 2 TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 1764 | 370 | approx. 0.0003614 | 0.0018766 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 2 TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 2166 | 2765 | approx. 0.0015991 | 0.0034757 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 2 TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 4362 | 1268 | approx. 0.0010702 | 0.0045459 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 3 ARCHITECTURE_DESIGN / analysis, attempt 1 | gpt-6-luna | 3548 | 488 | approx. 0.0005988 | 0.0051447 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 3 ARCHITECTURE_DESIGN / generation, attempt 1 (incomplete: max_output_tokens, retried) | gpt-6-luna | 4096 | 2000 | approx. 0.0014096 | 0.0065543 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 3 ARCHITECTURE_DESIGN / generation, attempt 2 | gpt-6-luna | 4132 | 1725 | approx. 0.0012757 | 0.0078300 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 3 ARCHITECTURE_DESIGN / validation, attempt 1 | gpt-6-luna | 5700 | 1382 | approx. 0.0012610 | 0.0090910 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 4 DATABASE_DESIGN / analysis, attempt 1 | gpt-6-luna | 5455 | 678 | approx. 0.0008845 | 0.0099755 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 4 DATABASE_DESIGN / generation, attempt 1 (incomplete: max_output_tokens, retried) | gpt-6-luna | 6182 | 2200 | approx. 0.0017182 | 0.0116937 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 4 DATABASE_DESIGN / generation, attempt 2 | gpt-6-luna | 6218 | 3545 | approx. 0.0023943 | 0.0140880 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 4 DATABASE_DESIGN / validation, attempt 1 | gpt-6-luna | 8281 | 1292 | approx. 0.0014741 | 0.0155621 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 5 API_DESIGN / analysis, attempt 1 | gpt-6-luna | 7266 | 593 | approx. 0.0010231 | 0.0165852 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 5 API_DESIGN / generation, attempt 1 (incomplete: max_output_tokens, retried) | gpt-6-luna | 7944 | 2400 | approx. 0.0019944 | 0.0185796 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 5 API_DESIGN / generation, attempt 2 | gpt-6-luna | 7980 | 2089 | approx. 0.0018425 | 0.0204221 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 5 API_DESIGN / validation, attempt 1 | gpt-6-luna | 9907 | 1301 | approx. 0.0016412 | 0.0220633 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 6 SECURITY_ANALYSIS / analysis, attempt 1 | gpt-6-luna | 10502 | 773 | approx. 0.0014367 | 0.0235000 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 6 SECURITY_ANALYSIS / generation, attempt 1 (incomplete: max_output_tokens, retried) | gpt-6-luna | 11235 | 2200 | approx. 0.0022235 | 0.0257235 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 6 SECURITY_ANALYSIS / generation, attempt 2 | gpt-6-luna | 11271 | 1971 | approx. 0.0021126 | 0.0278361 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 6 SECURITY_ANALYSIS / validation, attempt 1 | gpt-6-luna | 13069 | 1147 | approx. 0.0018804 | 0.0297165 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 7 DEVELOPMENT_PLAN / analysis, attempt 1 | gpt-6-luna | 12713 | 771 | approx. 0.0016568 | 0.0313733 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 7 DEVELOPMENT_PLAN / generation, attempt 1 (incomplete: max_output_tokens, retried) | gpt-6-luna | 15330 | 2600 | approx. 0.0028330 | 0.0342063 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 7 DEVELOPMENT_PLAN / generation, attempt 2 | gpt-6-luna | 15366 | 3163 | approx. 0.0031181 | 0.0373244 |
| 2026-12-19 | Baseline A, run f1d009bf: Stage 7 DEVELOPMENT_PLAN / validation, attempt 1 | gpt-6-luna | 17988 | 1292 | approx. 0.0024448 | 0.0397692 |

## Block: KB retrieval A/B experiment (architectai_e2e), opened 2026-12-19

Hard limit: 0.30 USD for the block (set by the user). Opening the block is not permission to call the LLM: every real run (P5, then the full B run) needs a separate go-ahead. Expected spend about 0.08 USD (estimate, not confirmed).

| Date | Purpose | Model | Input tokens | Output tokens | Cost (USD, actual/approx.) | Running total |
|------|---------|-------|--------------|---------------|----------------------------|---------------|
| 2026-12-19 | KB A/B Stage 2 isolated run A1 (baseline): TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 1764 | 319 | approx. 0.0003359 | 0.0003359 |
| 2026-12-19 | KB A/B Stage 2 isolated run A1 (baseline): TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 2147 | 2746 | approx. 0.0015877 | 0.0019236 |
| 2026-12-19 | KB A/B Stage 2 isolated run A1 (baseline): TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 4098 | 1110 | approx. 0.0009648 | 0.0028884 |
| 2026-12-19 | KB A/B Stage 2 isolated run B1 (retrieval): TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 5594 | 544 | approx. 0.0008314 | 0.0037198 |
| 2026-12-19 | KB A/B Stage 2 isolated run B1 (retrieval): TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 6119 | 2923 | approx. 0.0020734 | 0.0057932 |
| 2026-12-19 | KB A/B Stage 2 isolated run B1 (retrieval): TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 7842 | 1358 | approx. 0.0014632 | 0.0072564 |
| 2026-12-19 | KB A/B Stage 2 isolated run A2 (baseline): TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 1764 | 305 | approx. 0.0001704 | 0.0074268 |
| 2026-12-19 | KB A/B Stage 2 isolated run A2 (baseline): TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 2144 | 2626 | approx. 0.0015274 | 0.0089542 |
| 2026-12-19 | KB A/B Stage 2 isolated run A2 (baseline): TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 4242 | 931 | approx. 0.0008897 | 0.0098439 |
| 2026-12-19 | KB A/B Stage 2 isolated run B2 (retrieval): TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 5594 | 494 | approx. 0.0003032 | 0.0101471 |
| 2026-12-19 | KB A/B Stage 2 isolated run B2 (retrieval): TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 6156 | 2770 | approx. 0.0020006 | 0.0121477 |
| 2026-12-19 | KB A/B Stage 2 isolated run B2 (retrieval): TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 8012 | 1355 | approx. 0.0014787 | 0.0136264 |
| 2026-12-19 | KB A/B Stage 2 isolated run A3 (baseline): TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 1764 | 365 | approx. 0.0002004 | 0.0138268 |
| 2026-12-19 | KB A/B Stage 2 isolated run A3 (baseline): TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 2174 | 2650 | approx. 0.0015424 | 0.0153692 |
| 2026-12-19 | KB A/B Stage 2 isolated run A3 (baseline): TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 4206 | 985 | approx. 0.0009131 | 0.0162823 |
| 2026-12-19 | KB A/B Stage 2 isolated run B3 (retrieval): TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 5594 | 402 | approx. 0.0002572 | 0.0165395 |
| 2026-12-19 | KB A/B Stage 2 isolated run B3 (retrieval): TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 6135 | 3027 | approx. 0.0021270 | 0.0186665 |
| 2026-12-19 | KB A/B Stage 2 isolated run B3 (retrieval): TECHNOLOGY_SELECTION / validation, attempt 1 (failed) | gpt-6-luna | None | None | approx. 0.0000000 | 0.0186665 |
| 2026-12-19 | KB A/B Stage 2 isolated run B3 (retrieval): TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 5594 | 329 | approx. 0.0002207 | 0.0188872 |
| 2026-12-19 | KB A/B Stage 2 isolated run B3 (retrieval): TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 6093 | 2235 | approx. 0.0017268 | 0.0206140 |
| 2026-12-19 | KB A/B Stage 2 isolated run B3 (retrieval): TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 7765 | 925 | approx. 0.0012390 | 0.0218530 |

Block note (KB A/B, P5): six isolated Stage 2 runs, order A1 B1 A2 B2 A3 B3, one frozen retrieval snapshot (sha256 fcf29a40...). B3 attempt 1 failed in the validation substage with a provider "Connection error." (no response; its analysis and generation were billed and are the first two B3 rows above, the validation row is the failed request). The B3 rows after it are retry 1 of at most 2 and are the B3 result. Totals: A runs 0.0081318, B runs 0.0112 (B1 0.004368, B2 0.0037825, B3 retry 0.0031865), failed B3 attempt 0.0023842; block total 0.021853 of the 0.30 limit (approx., from provider-reported tokens at 0.10 / 0.50 USD per million).

## Block: Primary database acceptance run (architectai_bd), opened 2026-12-20

Authorized by the user for this block only: one full real 7-stage run on `architectai_bd` (an explicit exception to
rule 3), hard cap 0.30 USD, at most 2 retries on a provider error. Estimate before the run: about 0.03-0.08 USD
(21 calls, at most ~20k input / ~4k output tokens each at 0.10 / 0.50 USD per million; worst case with retries ~0.12).
Run started through the browser UI, MANUAL approval, knowledge mode `retrieval`.

| Date | Purpose | Model | Input tokens | Output tokens | Cost (USD, actual/approx.) | Running total |
|------|---------|-------|--------------|---------------|----------------------------|---------------|
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: PROJECT_ANALYSIS / analysis, attempt 1 | gpt-6-luna | 669 | 647 | approx. 0.0003904 | 0.0003904 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: PROJECT_ANALYSIS / generation, attempt 1 | gpt-6-luna | 1290 | 1093 | approx. 0.0006755 | 0.0010659 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: PROJECT_ANALYSIS / validation, attempt 1 | gpt-6-luna | 2897 | 1033 | approx. 0.0008062 | 0.0018721 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: TECHNOLOGY_SELECTION / analysis, attempt 1 | gpt-6-luna | 6581 | 797 | approx. 0.0010566 | 0.0029287 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: TECHNOLOGY_SELECTION / generation, attempt 1 | gpt-6-luna | 7379 | 2628 | approx. 0.0020519 | 0.0049806 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: TECHNOLOGY_SELECTION / validation, attempt 1 | gpt-6-luna | 9080 | 1432 | approx. 0.0016240 | 0.0066046 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: ARCHITECTURE_DESIGN / analysis, attempt 1 | gpt-6-luna | 5031 | 813 | approx. 0.0009096 | 0.0075142 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: ARCHITECTURE_DESIGN / generation, attempt 1 | gpt-6-luna | 5780 | 1763 | approx. 0.0014595 | 0.0089737 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: ARCHITECTURE_DESIGN / validation, attempt 1 | gpt-6-luna | 7395 | 1668 | approx. 0.0015735 | 0.0105472 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DATABASE_DESIGN / analysis, attempt 1 | gpt-6-luna | 7327 | 1032 | approx. 0.0012487 | 0.0117959 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DATABASE_DESIGN / generation, attempt 1 (truncated output, engine token-limit retry) | gpt-6-luna | 8337 | 2200 | approx. 0.0019337 | 0.0137296 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DATABASE_DESIGN / generation, attempt 2 (truncated output, engine token-limit retry) | gpt-6-luna | 8373 | 4400 | approx. 0.0030373 | 0.0167669 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DATABASE_DESIGN / generation, attempt 3 | gpt-6-luna | 8392 | 3965 | approx. 0.0028217 | 0.0195886 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DATABASE_DESIGN / validation, attempt 1 | gpt-6-luna | 11499 | 1567 | approx. 0.0019334 | 0.0215220 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: API_DESIGN / analysis, attempt 1 | gpt-6-luna | 10679 | 1015 | approx. 0.0015754 | 0.0230974 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: API_DESIGN / generation, attempt 1 (truncated output, engine token-limit retry) | gpt-6-luna | 11563 | 2400 | approx. 0.0023563 | 0.0254537 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: API_DESIGN / generation, attempt 2 (truncated output, engine token-limit retry) | gpt-6-luna | 11599 | 4800 | approx. 0.0035599 | 0.0290136 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: API_DESIGN / generation, attempt 3 | gpt-6-luna | 11618 | 4054 | approx. 0.0031888 | 0.0322024 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: API_DESIGN / validation, attempt 1 | gpt-6-luna | 14524 | 1931 | approx. 0.0024179 | 0.0346203 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: SECURITY_ANALYSIS / analysis, attempt 1 | gpt-6-luna | 14869 | 1126 | approx. 0.0020499 | 0.0366702 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: SECURITY_ANALYSIS / generation, attempt 1 (truncated output, engine token-limit retry) | gpt-6-luna | 15901 | 2200 | approx. 0.0026901 | 0.0393603 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: SECURITY_ANALYSIS / generation, attempt 2 | gpt-6-luna | 15937 | 2291 | approx. 0.0027392 | 0.0420995 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: SECURITY_ANALYSIS / validation, attempt 1 | gpt-6-luna | 18457 | 1695 | approx. 0.0026932 | 0.0447927 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DEVELOPMENT_PLAN / analysis, attempt 1 | gpt-6-luna | 17603 | 1016 | approx. 0.0022683 | 0.0470610 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DEVELOPMENT_PLAN / generation, attempt 1 (truncated output, engine token-limit retry) | gpt-6-luna | 21643 | 2600 | approx. 0.0034643 | 0.0505253 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DEVELOPMENT_PLAN / generation, attempt 2 | gpt-6-luna | 21679 | 4351 | approx. 0.0043434 | 0.0548687 |
| 2026-12-20 | Acceptance run 170ca3b7 on architectai_bd: DEVELOPMENT_PLAN / validation, attempt 1 | gpt-6-luna | 25268 | 2142 | approx. 0.0035978 | 0.0584665 |

Block note: one real MANUAL run, all 7 stages passed the validation gate and were approved; 27 requests (21 substages + 6 automatic `MAX_OUTPUT_TOKEN_RETRIES` retries after truncated output; no provider errors, no manual retries). Totals: 301370 input, 56659 output tokens, block total approx. 0.0584665 USD of the 0.30 cap (provider-reported tokens priced at 0.10 / 0.50 USD per million by `backend/workflow_pricing.py`).
