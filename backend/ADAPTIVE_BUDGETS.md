# ArchitectAI adaptive token budgets (OpenAI API only)

The workflow targets the configured OpenAI API model and does not fall back to local models or another provider.

## Input budgets

Each substage starts with its configured input budget. Context preparation may reduce optional context according to the existing projection/reduction policy. The final request must remain within the configured model context window, provider input limit, and safety margin. The workflow must not blindly increase a model's actual context limit.

## Output budgets

When the Responses API indicates an incomplete response specifically because the output-token limit was reached, the workflow may retry that substage with a larger output budget. Retries are bounded by the configured/provider output ceiling and `MAX_OUTPUT_TOKEN_RETRIES`. Other failures (authentication, rate limits, network errors, schema errors) are not treated as output truncation and must not trigger token-budget increases.

## Usage and cost

Usage analytics records input/output tokens and available cached/reasoning token details, plus retry and budget-adjustment metadata. Cost is an estimate based on the pricing table in `workflow_pricing.py`; unknown model pricing or missing usage fields produce an unknown cost rather than a fabricated value. Verify pricing against the current OpenAI pricing page before relying on estimates.

## Operational notes

- Configure `OPENAI_API_KEY` in `.env`.
- Configure the intended API model through `LLM_MODEL` (default: `gpt-6-luna`).
- No local vLLM endpoint or local-model fallback is configured.
- Successful prior substages are retained; retries apply to the currently incomplete substage only.
