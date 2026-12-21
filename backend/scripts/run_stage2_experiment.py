"""Isolated Stage 2 A/B experiment: baseline vs Knowledge Base retrieval.

Runs ONLY Technology Selection, from the approved Stage 1 result of a finished
Baseline run, so the Knowledge Base is the one thing that differs.  It reads the
database (read-only transaction) and writes nothing to it: results go to
``experiments/kb_ab/`` as JSON and CSV, and every real request is logged in
``docs/llm-spend.md``.  Nothing is written to ``experiment_*`` tables.

    python -m backend.scripts.run_stage2_experiment preflight
    python -m backend.scripts.run_stage2_experiment run --provider fake --out <dir>
    python -m backend.scripts.run_stage2_experiment run --provider real --confirm-real
    python -m backend.scripts.run_stage2_experiment export

``--provider real`` makes paid requests with the model from ``LLM_MODEL``; it is
refused unless ``--confirm-real`` is given, the target database is
``architectai_e2e`` / ``architectai_test`` and the cost guards allow it.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

SOURCE_RUN_ID = "f1d009bf-eb75-4b33-a740-b0c4ac0703ab"  # Baseline A (architectai_e2e)
DEFAULT_OUT = ROOT / "experiments" / "kb_ab"
LEDGER = ROOT / "docs" / "llm-spend.md"
ORDER = ["A1", "B1", "A2", "B2", "A3", "B3"]  # interleaved to spread provider drift
STOP_AT_USD = 0.24  # the user asked to stop and ask here
BLOCK_LIMIT_USD = 0.30
# Conservative per-run cost bounds used only for the guard (Baseline A Stage 2 cost 0.0030).
RUN_COST_BOUND = {"A": 0.0060, "B": 0.0100}


def _bootstrap_environment() -> dict:
    """Point the application at a safe database before settings are loaded."""
    from dotenv import dotenv_values
    from sqlalchemy.engine import make_url

    values = dotenv_values(ROOT / ".env")
    raw = os.environ.get("E2E_DATABASE_URL") or values.get("E2E_DATABASE_URL")
    if not raw:
        raise SystemExit("E2E_DATABASE_URL is not configured.")
    url = make_url(raw)
    if url.database not in ("architectai_e2e", "architectai_test"):
        raise SystemExit(f"Refusing: database {url.database!r} is not an E2E/test database.")
    if url.host not in ("127.0.0.1", "localhost"):
        raise SystemExit("Refusing: the database host is not local.")
    working = make_url(os.environ.get("DATABASE_URL") or values.get("DATABASE_URL") or "x:///none")
    if working.database == url.database:
        raise SystemExit("Refusing: DATABASE_URL and the E2E URL point to the same database.")
    read_only = url.update_query_dict({"options": "-c default_transaction_read_only=on"})
    os.environ["DATABASE_URL"] = read_only.render_as_string(hide_password=False)
    os.environ["ENV"] = "test"
    os.environ.setdefault("JWT_SECRET", "e2e-experiment-secret-at-least-32-bytes-long")
    return {"database": url.database}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def load_stage1():
    from backend.app.db.repositories import recovery, runs
    from backend.app.db.session import session_scope
    from backend.workflow_models import StageId

    with session_scope() as session:
        import uuid

        run = runs.get_run(session, uuid.UUID(SOURCE_RUN_ID))
        if run is None or run.status != "COMPLETED":
            raise SystemExit("The source Baseline run is missing or not completed.")
        state = recovery.load_run_state(session, run)
        description = state.project_description
        stage1 = state.results_by_id[StageId.PROJECT_ANALYSIS]
        if stage1.validation_outcome.value != "passed":
            raise SystemExit("Stage 1 of the source run did not pass validation.")
        source_ledger, caveat_ledger = recovery.rebuild_ledgers(description, [stage1])
        return description, stage1, source_ledger, caveat_ledger


def build_snapshot(description, stage1):
    from backend import workflow_knowledge as wk
    from backend.app.db.session import session_scope
    from backend.app.services.knowledge_retrieval import retrieve

    with session_scope() as session:
        snapshot = retrieve(
            session,
            wk.KnowledgeMode.RETRIEVAL,
            stage1.generated_result,
            description,
            algorithm="kb-retrieval-2",
        )
    return snapshot


def _provider(kind: str):
    from backend.app.config import get_settings

    if kind == "fake":
        from backend.app.llm.fake_provider import FakeProvider

        return FakeProvider()
    os.environ["LLM_PROVIDER"] = "openai"
    get_settings.cache_clear()
    from backend.app.llm.factory import get_provider

    return get_provider()


def _estimates(description, stage1, source_ledger, caveat_ledger, snapshot, model):
    """Prompt sizes for the substage that depends only on Stage 1 (no LLM)."""
    from backend.workflow_context import SubstageName, build_stage_context, resolve_token_counter
    from backend.workflow_definitions import STAGES
    from backend.workflow_engine import SYSTEM_PROMPT, _build_substage_prompt
    from backend.workflow_models import StageId

    counter = resolve_token_counter(model)
    stage = next(s for s in STAGES if s.id is StageId.TECHNOLOGY_SELECTION)
    result = {"counter": counter.count_input_tokens("a", "b").method}
    for label, kb in (("A", None), ("B", snapshot.to_context())):
        context = build_stage_context(
            stage, SubstageName.ANALYSIS, source_ledger, {StageId.PROJECT_ANALYSIS: stage1},
            caveat_ledger=caveat_ledger, knowledge_context=kb,
        )
        prompt = _build_substage_prompt(stage, stage.substages[0], context)
        result[f"analysis_input_tokens_{label}"] = counter.count_input_tokens(SYSTEM_PROMPT, prompt).count
    return result


def cost_estimate(pre: dict) -> dict:
    """Series estimate from preflight numbers; clearly an estimate, not billed cost."""
    from backend.workflow_pricing import estimate_request_cost_usd

    def request(inp, out):
        return estimate_request_cost_usd("gpt-6-luna", input_tokens=inp, output_tokens=out) or 0.0

    # Baseline A Stage 2 actuals (provider-reported): 1764/370, 2166/2765, 4362/1268.
    a_in = [pre["analysis_input_tokens_A"], 2166, 4362]
    b_extra = pre["analysis_input_tokens_B"] - pre["analysis_input_tokens_A"]
    a = request(a_in[0], 370) + request(a_in[1], 2765) + request(a_in[2], 1268)
    # B: the KB block is sent in all three substages; output grows (source/kb_slug, rationale).
    b = request(a_in[0] + b_extra, 450) + request(a_in[1] + b_extra, 3400) + request(a_in[2] + b_extra, 1500)
    b_retry = b + request(a_in[1] + b_extra, 4000)  # one output-limit retry of generation
    return {"per_run_A": round(a, 5), "per_run_B": round(b, 5), "per_run_B_with_one_retry": round(b_retry, 5),
            "series_expected": round(3 * a + 3 * b, 5), "series_worst": round(3 * request(a_in[1], 3200) + 3 * a + 3 * b_retry, 5)}


def cmd_preflight(args) -> None:
    _bootstrap_environment()
    from backend.app.config import get_settings

    settings = get_settings()
    description, stage1, source_ledger, caveat_ledger = load_stage1()
    first = build_snapshot(description, stage1)
    second = build_snapshot(description, stage1)
    pre = _estimates(description, stage1, source_ledger, caveat_ledger, first, settings.llm_model)
    est = cost_estimate(pre)
    print(json.dumps({
        "model": settings.llm_model, "provider_setting": settings.llm_provider,
        "stage1_run": SOURCE_RUN_ID, "description_sha256": hashlib.sha256(description.encode()).hexdigest()[:16],
        "snapshot_sha256": first.content_sha256, "snapshot_reproducible": first.content_sha256 == second.content_sha256,
        "entries": len(first.entries), "kb_block_tokens": first.tokens, "algorithm": first.algorithm_version,
        "prompt_estimates": pre, "cost_estimate_usd": est,
        "baseline_A_actual_analysis_input_tokens": 1764,
    }, indent=1))


class _Recorder:
    """Collects every attempt of a stage execution (raw response, usage, error)."""

    def __init__(self) -> None:
        self.attempts: list[dict] = []
        self._open: dict[tuple[str, int], dict] = {}

    def __call__(self, event) -> None:
        key = (event.substage, event.attempt_number)
        entry = self._open.setdefault(key, {"substage": event.substage, "attempt": event.attempt_number,
                                            "events": [], "raw_response": None, "usage": None, "error": None})
        if key not in [(a["substage"], a["attempt"]) for a in self.attempts]:
            self.attempts.append(entry)
        entry["events"].append(event.status)
        if event.response_text is not None:
            entry["raw_response"] = event.response_text
        if event.usage_record is not None:
            entry["usage"] = event.usage_record.model_dump(mode="json")
        if event.error:
            entry["error"] = event.error
        if event.duration_seconds is not None:
            entry["duration_seconds"] = event.duration_seconds


def _requests(attempts: list[dict]) -> list[dict]:
    rows = []
    for attempt in attempts:
        usage = attempt.get("usage") or {}
        if not usage.get("request_sent"):
            continue
        rows.append({
            "substage": attempt["substage"], "attempt": attempt["attempt"],
            "status": usage.get("request_status"), "incomplete_reason": usage.get("incomplete_reason"),
            "input_tokens": usage.get("actual_input_tokens"), "output_tokens": usage.get("actual_output_tokens"),
            "estimated_input_tokens": usage.get("estimated_input_tokens"),
            "cost_usd": usage.get("estimated_cost_usd"),
        })
    return rows


def _ledger_rows(label: str, mode: str, rows: list[dict], running: float, model: str) -> tuple[list[str], float]:
    lines = []
    for row in rows:
        cost = row["cost_usd"] or 0.0
        running = round(running + cost, 7)
        note = ""
        if row["status"] == "incomplete":
            note = f" (incomplete: {row['incomplete_reason']}, retried)"
        elif row["status"] == "failed":
            note = " (failed)"
        lines.append(
            f"| {datetime.now(timezone.utc).date()} | KB A/B Stage 2 isolated run {label} ({mode}): "
            f"TECHNOLOGY_SELECTION / {row['substage']}, attempt {row['attempt']}{note} | {model} | "
            f"{row['input_tokens']} | {row['output_tokens']} | approx. {cost:.7f} | {running:.7f} |"
        )
    return lines, running


def _append_ledger(lines: list[str]) -> None:
    if not lines:
        return
    text = LEDGER.read_text(encoding="utf8")
    if not text.endswith("\n"):
        text += "\n"
    LEDGER.write_text(text + "\n".join(lines) + "\n", encoding="utf8")


def cmd_run(args) -> None:
    _bootstrap_environment()
    from backend.app.config import get_settings

    settings = get_settings()
    real = args.provider == "real"
    if real:
        if not args.confirm_real:
            raise SystemExit("Real requests need --confirm-real (the user's go-ahead).")
        if settings.llm_model != args.expect_model:
            raise SystemExit(f"LLM_MODEL is {settings.llm_model!r}, expected {args.expect_model!r}.")
    out = Path(args.out)
    (out / "runs").mkdir(parents=True, exist_ok=True)
    state_path = out / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"running_total_usd": 0.0, "done": {}}

    from backend.workflow_context import TokenBudgetConfig, resolve_token_counter
    from backend.workflow_definitions import STAGES
    from backend.workflow_engine import WorkflowUsageCollector, execute_stage
    from backend.workflow_models import StageId

    description, stage1, source_ledger, caveat_ledger = load_stage1()
    snapshot = build_snapshot(description, stage1)
    if (out / "snapshot_v2.json").exists():
        stored = json.loads((out / "snapshot_v2.json").read_text())
        if stored["content_sha256"] != snapshot.content_sha256:
            raise SystemExit("The catalog or algorithm changed since the snapshot was frozen; stopping.")
    else:
        (out / "snapshot_v2.json").write_text(json.dumps(snapshot.model_dump(mode="json"), indent=1, ensure_ascii=False), encoding="utf8")
    (out / "stage1_input.json").write_text(json.dumps({
        "source_run_id": SOURCE_RUN_ID, "project_description": description,
        "stage1_result": stage1.model_dump(mode="json"),
        "stage1_result_sha256": _sha(stage1.model_dump(mode="json")),
    }, indent=1, ensure_ascii=False), encoding="utf8")

    stage_definition = next(s for s in STAGES if s.id is StageId.TECHNOLOGY_SELECTION)
    pre = _estimates(description, stage1, source_ledger, caveat_ledger, snapshot, settings.llm_model)
    est = cost_estimate(pre)
    print(f"estimate (not billed): {est}")
    if est["series_worst"] >= STOP_AT_USD or est["series_expected"] >= BLOCK_LIMIT_USD:
        raise SystemExit(f"The estimate reaches the stop threshold ({STOP_AT_USD}); asking the user first.")

    for label in ORDER:
        if label in state["done"]:
            continue
        mode = "baseline" if label.startswith("A") else "retrieval"
        bound = RUN_COST_BOUND[label[0]] if real else 0.0
        if state["running_total_usd"] + bound >= STOP_AT_USD:
            print(f"STOP before {label}: running total {state['running_total_usd']:.5f} + bound {bound} reaches {STOP_AT_USD}. Ask the user.")
            break
        provider = _provider(args.provider)
        model = getattr(provider, "model", None)
        token_budget = TokenBudgetConfig.from_environment(model)
        discover = getattr(provider, "discover_capabilities", None)
        if callable(discover):
            try:
                capabilities = discover(timeout_seconds=token_budget.capability_discovery_timeout_seconds)
                if capabilities is not None:
                    token_budget = token_budget.with_discovered_capabilities(capabilities)
            except Exception as error:  # noqa: BLE001 - best effort, as in the executor
                print(f"capability discovery failed: {error}")
        counter = resolve_token_counter(model)
        usage = WorkflowUsageCollector(token_budget=token_budget, provider_name=getattr(provider, "provider_name", "openai"))
        recorder = _Recorder()
        started = time.perf_counter()
        record = {"label": label, "mode": mode, "started_at": _now(), "model": model, "provider": args.provider,
                  "retrieval_algorithm": snapshot.algorithm_version if mode == "retrieval" else None,
                  "snapshot_sha256": snapshot.content_sha256 if mode == "retrieval" else None,
                  "stage1_input": "stage1_input.json", "status": "error"}
        try:
            outcome = execute_stage(
                provider, stage_definition, description,
                source_ledger=source_ledger, caveat_ledger=caveat_ledger,
                dependency_results={StageId.PROJECT_ANALYSIS: stage1},
                token_budget=token_budget, token_counter=counter, usage=usage, model_name=model,
                on_substage_event=recorder,
                knowledge=snapshot if mode == "retrieval" else None,
            )
        except Exception as error:  # noqa: BLE001 - provider/network failure: stop, never loop
            record.update(error_type=type(error).__name__, error=str(error)[:500], attempts=recorder.attempts)
            (out / "runs" / f"{label}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False, default=str), encoding="utf8")
            rows = _requests(recorder.attempts)
            lines, running = _ledger_rows(label, mode, rows, state["running_total_usd"], model or "?")
            if real:
                _append_ledger(lines)
            state["running_total_usd"] = running
            state_path.write_text(json.dumps(state, indent=1))
            raise SystemExit(f"{label}: provider/runtime error {type(error).__name__}: {str(error)[:300]}. Stopped; analyse before any retry.")
        record["duration_seconds"] = round(time.perf_counter() - started, 2)
        rows = _requests(recorder.attempts)
        record["requests"] = rows
        record["attempts"] = recorder.attempts
        record["usage_totals"] = {
            "requests": len(rows),
            "input_tokens": sum(r["input_tokens"] or 0 for r in rows),
            "output_tokens": sum(r["output_tokens"] or 0 for r in rows),
            "cost_usd": round(sum(r["cost_usd"] or 0.0 for r in rows), 7),
            "retries": sum(1 for r in rows if r["status"] != "succeeded"),
        }
        if outcome.error is not None:
            record.update(status="error", error=outcome.error.description, error_substage=outcome.error.substage)
        else:
            result = outcome.stage_result
            record.update(status="completed", validation_outcome=result.validation_outcome.value,
                          stage_result=result.model_dump(mode="json"),
                          findings=[f.model_dump(mode="json") for f in result.validation.findings],
                          warnings=list(result.warnings), assumptions=list(result.assumptions))
        (out / "runs" / f"{label}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False, default=str), encoding="utf8")
        lines, running = _ledger_rows(label, mode, rows, state["running_total_usd"], model or "?")
        if real:
            _append_ledger(lines)
        state["running_total_usd"] = running
        state["done"][label] = {"status": record["status"], "cost_usd": record["usage_totals"]["cost_usd"]}
        state_path.write_text(json.dumps(state, indent=1))
        print(f"{label} {mode}: {record['status']} requests={len(rows)} tokens={record['usage_totals']['input_tokens']}/{record['usage_totals']['output_tokens']} "
              f"cost={record['usage_totals']['cost_usd']} running={state['running_total_usd']:.5f}")
        if record["status"] != "completed":
            print(f"{label} did not complete; stopping to analyse before any retry.")
            break
    cmd_export(args)


def cmd_export(args) -> None:
    out = Path(args.out)
    runs = [json.loads((out / "runs" / f"{label}.json").read_text(encoding="utf8"))
            for label in ORDER if (out / "runs" / f"{label}.json").exists()]
    summary, usage, techs, findings = [], [], [], []
    for r in runs:
        totals = r.get("usage_totals", {})
        generated = (r.get("stage_result") or {}).get("generated_result", {})
        technologies = generated.get("technologies", [])
        summary.append({
            "run": r["label"], "mode": r["mode"], "status": r["status"], "validation_outcome": r.get("validation_outcome"),
            "model": r.get("model"), "retrieval_algorithm": r.get("retrieval_algorithm"), "snapshot_sha256": r.get("snapshot_sha256"),
            "requests": totals.get("requests"), "input_tokens": totals.get("input_tokens"), "output_tokens": totals.get("output_tokens"),
            "cost_usd": totals.get("cost_usd"), "retries": totals.get("retries"), "findings": len(r.get("findings", [])),
            "blocking_findings": sum(1 for f in r.get("findings", []) if f["severity"] == "blocking"),
            "technologies": len(technologies), "kb_sourced": sum(1 for t in technologies if t.get("source") == "knowledge_base"),
            "duration_seconds": r.get("duration_seconds"),
        })
        for q in r.get("requests", []):
            usage.append({"run": r["label"], **q})
        for t in technologies:
            techs.append({"run": r["label"], "mode": r["mode"], "category": t["category"], "recommended": t["recommended"],
                          "source": t.get("source"), "kb_slug": t.get("kb_slug"), "alternatives": "; ".join(a["name"] for a in t.get("alternatives", []))})
        for f in r.get("findings", []):
            findings.append({"run": r["label"], "mode": r["mode"], **f})

    def write(name: str, rows: list[dict]) -> None:
        if not rows:
            return
        with (out / name).open("w", newline="", encoding="utf8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list({k: None for row in rows for k in row}))
            writer.writeheader()
            writer.writerows(rows)

    write("summary.csv", summary)
    write("usage.csv", usage)
    write("technologies.csv", techs)
    write("findings.csv", findings)
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf8")
    # Blind pack: shuffled labels, KB-only fields removed. The key is a separate file.
    done = [r for r in runs if r["status"] == "completed"]
    if done:
        labels = [f"X{i}" for i in range(1, len(done) + 1)]
        random.Random(20261219).shuffle(labels)
        key, blocks = {}, []
        for label, r in zip(labels, done):
            key[label] = r["label"]
            generated = json.loads(json.dumps(r["stage_result"]["generated_result"]))
            for t in generated["technologies"]:
                t.pop("source", None)
                t.pop("kb_slug", None)
            blocks.append((label, generated))
        blocks.sort(key=lambda b: int(b[0][1:]))
        (out / "blind_key.json").write_text(json.dumps(key, indent=1), encoding="utf8")
        lines = ["# Blind pack: Technology Selection results", "",
                 "Source and catalog-slug fields are removed; wording may still hint at the mode.", ""]
        for label, generated in blocks:
            lines += [f"## {label}", "", f"Overall: {generated['overall_justification']}", ""]
            for t in generated["technologies"]:
                lines += [f"### {t['category']}: {t['recommended']}", t["description"], "", f"Rationale: {t['rationale']}",
                          "Advantages: " + "; ".join(t.get("advantages", [])), "Disadvantages: " + "; ".join(t.get("disadvantages", [])),
                          "Limitations: " + "; ".join(t.get("limitations", [])),
                          "Alternatives: " + "; ".join(f"{a['name']} ({a.get('reason_not_selected', '')})" for a in t.get("alternatives", [])), ""]
        (out / "blind_pack.md").write_text("\n".join(lines), encoding="utf8")
    print(f"exported {len(runs)} run(s) to {out}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # paths contain non-ASCII characters
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("preflight")
    run = sub.add_parser("run")
    run.add_argument("--provider", choices=["fake", "real"], default="fake")
    run.add_argument("--confirm-real", action="store_true")
    run.add_argument("--expect-model", default="gpt-6-luna")
    run.add_argument("--out", default=str(DEFAULT_OUT))
    export = sub.add_parser("export")
    export.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    {"preflight": cmd_preflight, "run": cmd_run, "export": cmd_export}[args.command](args)


if __name__ == "__main__":
    main()
