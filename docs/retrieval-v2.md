# Knowledge Base retrieval: algorithm v2 (`kb-retrieval-2`)

`kb-retrieval-1` stays available (`retrieve(..., algorithm="kb-retrieval-1")`) and is pinned by tests; stored snapshots keep the algorithm version, parameters and hash they were created with. New runs use v2.

## Why v1 missed `nestjs`, `spring-boot` and `typescript`

Measured on the Stage 1 result of Baseline A (control web project), per category:

1. **The query was made of domain words.** "events", "students", "calendars", "notifications" say what the product is about, not what technology it needs. They matched catalog prose only by accident, so the full-text ranks (0.09 to 0.23) were noise.
2. **Ties were broken alphabetically.** Every technology without an accidental match scored the same status-only 0.2, and the order inside a tie was the slug. The per-category cut then dropped the tail: `nestjs`, `spring-boot` (Backend, 6th and 7th) and `typescript` (Languages, 8th of 8). Raising the cap would only have moved the cut.
3. **Relations were used too late.** They were read after selection, to add `REQUIRES` targets. `express` ALTERNATIVE_TO `nestjs` and `react` COMPATIBLE_WITH `typescript` never influenced which entries were picked.
4. **Languages competed with frameworks on text.** A language is chosen because of a framework or platform, not because its description matches the product.
5. **Gaps were judged wrongly.** `no_text_match` fired only if every top entry was a fallback. Two accidental matches in Frontend were enough to report no gap although nothing was relevant.

## v2

1. **Facets from technical cues.** Cue words in the Stage 1 result switch on facets (web, mobile, api_backend, data_records, search, messaging, ai_ml, cloud_hosting, containers_devops, testing, enterprise_scale, rapid_prototype, content, analytics). Technology-facing fields (project type, technical and business constraints, non-functional requirements, integrations) count double. A facet names catalog categories and technology-side search terms; it never names a technology.
2. **Direct evidence.** An explicit mention of a name, slug or non-ambiguous alias (+3; `go`, `next`, `spring`, `swift`, `elastic`... need a longer form such as `golang` or `next.js`), plus a full-text match of each active facet's terms against `search_vector` (one rank per facet, computed in SQL, weighted by facet strength and gated by category).
3. **Relational evidence.** From the directly evidenced leaders of each category: ALTERNATIVE_TO neighbours in the same category (so choices can be compared), COMPATIBLE_WITH/REQUIRES neighbours (so a framework brings its language), and REQUIRES targets.
4. **Selection.** Categories come from the active facets (default Frontend, Backend, Databases if none), plus Programming Languages when a framework, mobile or AI category is present. Per category: the best 4 direct entries (never cut inside a near-tie, 0.8 of the last kept), then up to 3 relational ones.
5. **No arbitrary cuts.** If the cues match more than half of a category they do not discriminate, so the whole category is shown (up to 8) with a `weak_match` gap. With no direct match at all the category is shown with `no_relevant_match`. Filler order is catalog connectivity, then slug, never relevance.
6. **Coverage gaps.** `no_active_entries`, `category_not_in_catalog`, `no_category_rule`, `no_relevant_match` (records exist but nothing is relevant), `weak_match`, and `underspecified_input` when Stage 1 has no non-functional requirements, integrations or technical constraints. The snapshot stores the facets, why each entry was shown (`matched_on`) and the real token count.
7. **Budget by real tokens.** Trimming uses the tokenizer of `LLM_MODEL` (`resolve_token_counter`); characters / 4 is kept only as the legacy estimate.

Nothing in the algorithm refers to a particular project; the control project is one of five fixtures in `backend/tests/fixtures/`.

## Results (catalog of 50 entries, all DRAFT)

Control web project (Stage 1 of Baseline A):

| | v1 | v2 |
|---|---|---|
| entries / relations | 20 / 16 | 23 / 22 |
| `nestjs` | no | yes (alternative of `express`) |
| `typescript` | no | yes (companion of `react`, `nextjs`, `javascript`) |
| `spring-boot` | no | yes, but as a fallback: no project cue singles it out |
| gaps | none | `weak_match` for Frontend, Backend, Databases; `underspecified_input` |

Other fixtures (v2): a mobile and ML app gets Mobile, AI/ML, Backend, Databases and Languages, no Frontend (only `react` as the dependency of `react-native`); a containerised REST API platform gets Backend, Cloud, Infrastructure (`kubernetes` first, named in the project type), DevOps, no Frontend, and a `no_relevant_match` gap for Databases; a "Django and PostgreSQL" portal puts `django` and `postgresql` first with `explicit_mention`; "go live next spring" selects none of `go`, `nextjs`, `spring-boot`.

**Limitation.** With 3 to 8 entries per category and a catalog without performance, scalability or hardware data, lexical cues match most of a category. v2 therefore behaves mostly as a category selector with relations and honest gaps, and says so (`weak_match`). Within a category it cannot rank by fit; the model has to, using the shown entries.

## Tokens (tokenizer of `LLM_MODEL`)

`resolve_token_counter("gpt-6-luna")` finds no exact tokenizer for the model and uses `tiktoken o200k_base` (label `tiktoken-o200k_base-approximation:gpt-6-luna`). Checked against what the provider billed in Baseline A: for the three Stage 1 prompts the counter is within 6 tokens (0.3% to 1%, a fixed chat overhead); for the three Stage 2 prompts the rebuilt prompt is exactly 417 tokens short in every substage, which is the caveat text of the real Stage 1 validation that the rebuild lacks, not tokenizer drift. The table adds that 417 back.

Control project, Stage 2 prompt per substage (analysis / generation / validation), against the input limits 10000 / 12000 / 14000:

| mode | entries | KB block | prompt tokens | char/4 estimate of the block |
|---|---|---|---|---|
| baseline (actual, provider-reported) | 0 | 0 | 1764 / 2166 / 4362 | n/a |
| v1 retrieval | 20 | 2685 | 4529 / 5023 / 7127 | 3282 |
| v2 retrieval | 23 | 3750 | 5594 / 6088 / 8192 | 4611 |
| full catalog | 50 | 5379 | 7223 / 7717 / 9821 | 6533 |

Counts for the three modes are computed, not billed: only the baseline row is provider-reported. Characters / 4 over-estimates by 20 to 25%.
