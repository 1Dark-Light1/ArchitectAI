import argparse
from datetime import datetime, timezone
import json
import os
import sys
import time
import uuid
from pathlib import Path

from openai import OpenAI, OpenAIError


DEFAULT_MODEL = "Qwen/Qwen2.5-3B-Instruct-AWQ"
DEFAULT_BASE_URL = "http://localhost:8000/v1/"
DEFAULT_LOG_FILE = (
    Path(__file__).resolve().parent.parent / "logs" / "project_workflow_metrics.jsonl"
)
PREVIOUS_STAGE_CONTEXT_CHARS = 750

STAGES = (
    {
        "name": "1. Project Analysis",
        "focus": (
            "Analyze the project. Extract its goals, user groups, functional "
            "requirements, non-functional requirements, constraints, assumptions, "
            "and key risks. Separate stated requirements from assumptions."
        ),
        "max_tokens": 850,
    },
    {
        "name": "2. Technology Selection",
        "focus": (
            "Give exactly these lines, one choice per line: Frontend, Backend, "
            "Database, Authentication/Authorization, Payments (if required), and "
            "Hosting. Respect explicit exclusions; do not include an excluded "
            "technology in the answer, even as a rejected option. Do not add a "
            "state management library or orchestration platform without a concrete "
            "need. For commerce involving orders, payments, and inventory, choose "
            "a relational database unless the requirements clearly justify another "
            "model. Give one brief reason per choice."
        ),
        "max_tokens": 750,
    },
    {
        "name": "3. Architecture Design",
        "focus": (
            "Describe one coherent deployable architecture using the selected "
            "stack: frontend, backend/API, database, and external services only "
            "when required. Explain the main request/data flows and component "
            "boundaries. Prefer a modular monolith for a normal web application. "
            "Include every required feature and user/admin area from the original "
            "description. Never claim that a requested feature is unnecessary. Do "
            "not repeat a component list or introduce technologies not selected in "
            "the previous stage."
        ),
        "max_tokens": 900,
    },
    {
        "name": "4. Database Design",
        "focus": (
            "Design a database schema that fits the requirements and selected "
            "database. List the main tables or collections, important fields, "
            "relationships, and useful constraints or indexes. Include all entities "
            "directly required by the original description and no speculative "
            "features. Never store plaintext passwords. Avoid redundant entities "
            "when the data can be derived from the primary records. Keep it "
            "consistent with the architecture and technology selection."
        ),
        "max_tokens": 650,
    },
    {
        "name": "5. API Design",
        "focus": (
            "Propose the main API endpoints that support the requirements. Include "
            "HTTP method, route, purpose, and authentication needs. Use only "
            "endpoints for features explicitly required in the original description; "
            "do not invent generic /security, /testing, /database, or CI/CD routes. "
            "Keep endpoint names and data consistent with the architecture and "
            "database. Validate payment webhooks using the provider's signature, "
            "not a user JWT. Do not expose a list of all users. Users may access "
            "only their own private records; admin mutations require an admin role. "
            "Public catalog reads should not require login unless the description "
            "says otherwise."
        ),
        "max_tokens": 750,
    },
    {
        "name": "6. Development Plan",
        "focus": (
            "First check previous stages against the original description and "
            "correct any contradictions, excluded technologies, insecure data "
            "handling, invented endpoints, or inconsistent stack/schema/API "
            "decisions. Then provide an ordered implementation plan in 5-7 "
            "milestones, including tests and deployment. Each milestone must have "
            "a concrete outcome and respect dependencies. Do not add new "
            "technologies. Every feature explicitly requested by the user is "
            "required; never label it optional or omit it. Output only the corrected "
            "plan, not a copy of earlier stage results."
        ),
        "max_tokens": 1600,
    },
)

SYSTEM_PROMPT = """
You are a senior software architect helping plan a real software project.

Use the original project description as the source of truth. Previous stage
results are drafts: correct them if they conflict with the description or with
sound engineering practice.

Use the same language as the original project description in every stage; never
switch languages between stages. Be concise, specific, and technically
consistent. Do not invent requirements or add generic components and endpoints.
Prefer the simplest solution that satisfies the stated needs. Explicitly respect
all constraints in the project description. Answer only the current stage:
do not repeat, quote, or reproduce previous-stage output. Use a short heading and
at most 7 concise bullets; do not add introductory or concluding paragraphs.
""".strip()


def build_stage_prompt(project_description, completed_stages, focus):
    prompt_parts = [f"PROJECT DESCRIPTION:\n{project_description}"]

    relevant_stages = [
        stage for stage in completed_stages if stage[0] != "1. Project Analysis"
    ][-4:]
    if relevant_stages:
        prompt_parts.append("RESULTS FROM PREVIOUS STAGES:")
        for stage_name, stage_output in relevant_stages:
            context_output = stage_output[:PREVIOUS_STAGE_CONTEXT_CHARS]
            if len(stage_output) > PREVIOUS_STAGE_CONTEXT_CHARS:
                context_output += "\n[Earlier result shortened to fit the model context.]"
            prompt_parts.append(f"\n{stage_name}:\n{context_output}")

    prompt_parts.append(f"\nCURRENT STAGE:\n{focus}")
    return "\n\n".join(prompt_parts)


def usage_value(usage, field):
    value = getattr(usage, field, None)
    return int(value) if value is not None else None


def format_token_count(value):
    return f"{value:,}" if value is not None else "not reported"


def append_metrics(log_file, event):
    log_path = Path(log_file).expanduser()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **event,
    }
    with log_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
        file.flush()


def run_workflow(client, model, project_description, log_file=DEFAULT_LOG_FILE):
    completed_stages = []
    stage_results = []
    totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    usage_reports = 0
    model_request_time = 0.0
    run_id = uuid.uuid4().hex
    workflow_start = time.perf_counter()

    for stage_index, stage in enumerate(STAGES, start=1):
        print("\n" + "=" * 78)
        print(stage["name"])
        print("=" * 78)

        request_start = time.perf_counter()
        try:
            reply = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": build_stage_prompt(
                            project_description,
                            completed_stages,
                            stage["focus"],
                        ),
                    },
                ],
                temperature=0.1,
                max_tokens=stage["max_tokens"],
            )
        except Exception as error:
            request_time = time.perf_counter() - request_start
            model_request_time += request_time
            append_metrics(
                log_file,
                {
                    "event": "stage_result",
                    "run_id": run_id,
                    "model": model,
                    "server": str(client.base_url),
                    "stage_number": stage_index,
                    "stage": stage["name"],
                    "status": "error",
                    "request_seconds": round(request_time, 4),
                    "error_type": type(error).__name__,
                    "error": str(error),
                },
            )
            workflow_time = time.perf_counter() - workflow_start
            append_metrics(
                log_file,
                {
                    "event": "workflow_summary",
                    "run_id": run_id,
                    "model": model,
                    "server": str(client.base_url),
                    "status": "error",
                    "completed_stages": len(stage_results),
                    "model_request_seconds": round(model_request_time, 4),
                    "workflow_seconds": round(workflow_time, 4),
                    "input_tokens": totals["prompt_tokens"] if usage_reports else None,
                    "output_tokens": totals["completion_tokens"] if usage_reports else None,
                    "total_tokens": totals["total_tokens"] if usage_reports else None,
                },
            )
            raise
        request_time = time.perf_counter() - request_start
        model_request_time += request_time

        output = reply.choices[0].message.content
        if not output or not output.strip():
            append_metrics(
                log_file,
                {
                    "event": "stage_result",
                    "run_id": run_id,
                    "model": model,
                    "server": str(client.base_url),
                    "stage_number": stage_index,
                    "stage": stage["name"],
                    "status": "error",
                    "request_seconds": round(request_time, 4),
                    "error": "The model returned an empty response.",
                },
            )
            workflow_time = time.perf_counter() - workflow_start
            append_metrics(
                log_file,
                {
                    "event": "workflow_summary",
                    "run_id": run_id,
                    "model": model,
                    "server": str(client.base_url),
                    "status": "error",
                    "completed_stages": len(stage_results),
                    "model_request_seconds": round(model_request_time, 4),
                    "workflow_seconds": round(workflow_time, 4),
                    "input_tokens": totals["prompt_tokens"] if usage_reports else None,
                    "output_tokens": totals["completion_tokens"] if usage_reports else None,
                    "total_tokens": totals["total_tokens"] if usage_reports else None,
                },
            )
            raise RuntimeError(f"The model returned an empty response at {stage['name']}.")

        usage = reply.usage
        finish_reason = reply.choices[0].finish_reason
        token_counts = {
            "prompt_tokens": usage_value(usage, "prompt_tokens") if usage else None,
            "completion_tokens": usage_value(usage, "completion_tokens") if usage else None,
            "total_tokens": usage_value(usage, "total_tokens") if usage else None,
        }
        if usage:
            usage_reports += 1
            for key, value in token_counts.items():
                if value is not None:
                    totals[key] += value

        completed_stages.append((stage["name"], output.strip()))
        stage_results.append(
            {
                "number": stage_index,
                "name": stage["name"],
                "request_time": request_time,
                "tokens": token_counts,
                "finish_reason": finish_reason,
            }
        )
        append_metrics(
            log_file,
            {
                "event": "stage_result",
                "run_id": run_id,
                "model": model,
                "server": str(client.base_url),
                "stage_number": stage_index,
                "stage": stage["name"],
                "status": "truncated" if finish_reason == "length" else "success",
                "finish_reason": finish_reason,
                "request_seconds": round(request_time, 4),
                "input_tokens": token_counts["prompt_tokens"],
                "output_tokens": token_counts["completion_tokens"],
                "total_tokens": token_counts["total_tokens"],
                "output_characters": len(output),
                "generation_tokens_per_second": (
                    round(token_counts["completion_tokens"] / request_time, 2)
                    if token_counts["completion_tokens"] is not None and request_time > 0
                    else None
                ),
            },
        )
        print(output.strip())
        if finish_reason == "length":
            print(
                f"\nWARNING: {stage['name']} reached max_tokens "
                f"({stage['max_tokens']}); its response may be incomplete.",
                file=sys.stderr,
            )

    workflow_time = time.perf_counter() - workflow_start

    print("\n" + "=" * 78)
    print("BENCHMARK")
    print("=" * 78)
    for result in stage_results:
        tokens = result["tokens"]
        print(
            f"{result['name']:<28} "
            f"{result['request_time']:>7.2f} sec | "
            f"in {format_token_count(tokens['prompt_tokens'])} | "
            f"out {format_token_count(tokens['completion_tokens'])}"
        )

    print("-" * 78)
    print(f"Model request time:   {model_request_time:.2f} sec")
    print(f"Total workflow time:  {workflow_time:.2f} sec")

    if usage_reports:
        print(f"Total input tokens:   {format_token_count(totals['prompt_tokens'])}")
        print(f"Total output tokens:  {format_token_count(totals['completion_tokens'])}")
        print(f"Total tokens:         {format_token_count(totals['total_tokens'])}")
        if model_request_time > 0 and totals["completion_tokens"] > 0:
            print(
                "Generation speed:     "
                f"{totals['completion_tokens'] / model_request_time:.2f} tokens/sec"
            )
    else:
        print("Token usage:          not reported by the model server")

    workflow_status = (
        "truncated"
        if any(result["finish_reason"] == "length" for result in stage_results)
        else "success"
    )
    append_metrics(
        log_file,
        {
            "event": "workflow_summary",
            "run_id": run_id,
            "model": model,
            "server": str(client.base_url),
            "status": workflow_status,
            "completed_stages": len(stage_results),
            "model_request_seconds": round(model_request_time, 4),
            "workflow_seconds": round(workflow_time, 4),
            "input_tokens": totals["prompt_tokens"] if usage_reports else None,
            "output_tokens": totals["completion_tokens"] if usage_reports else None,
            "total_tokens": totals["total_tokens"] if usage_reports else None,
            "generation_tokens_per_second": (
                round(totals["completion_tokens"] / model_request_time, 2)
                if usage_reports and model_request_time > 0
                else None
            ),
        },
    )
    print(f"Metrics log:          {Path(log_file).expanduser().resolve()}")
    if workflow_status == "truncated":
        print("WARNING: one or more stage responses were truncated.")
    print("=" * 78)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Generate a project plan in six sequential AI-assisted stages."
    )
    parser.add_argument(
        "description",
        nargs="*",
        help="Project description. If omitted, you will be prompted to enter it.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("LLM_MODEL", DEFAULT_MODEL),
        help="OpenAI-compatible model name (default: %(default)s)",
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("OPENAI_BASE_URL", DEFAULT_BASE_URL),
        help="Local OpenAI-compatible API URL (default: %(default)s)",
    )
    parser.add_argument(
        "--log-file",
        default=str(DEFAULT_LOG_FILE),
        help="Append stage and workflow metrics as JSON Lines (default: %(default)s)",
    )
    args = parser.parse_args()

    project_description = " ".join(args.description).strip()
    if not project_description:
        try:
            project_description = input("Describe your project: ").strip()
        except EOFError:
            project_description = ""

    if not project_description:
        parser.error("A non-empty project description is required.")

    client = OpenAI(api_key="not-needed", base_url=args.base_url)
    print(f"Model: {args.model}")
    print(f"Server: {args.base_url}")

    try:
        run_workflow(client, args.model, project_description, args.log_file)
    except (OpenAIError, RuntimeError, OSError) as error:
        print(f"\nWorkflow failed: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
