"""CLI for running the seven-stage workflow with full database persistence."""

from __future__ import annotations

import argparse
import json
import sys

from backend.app.config import get_settings
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.run_service import start_run


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the ArchitectAI workflow and persist it to PostgreSQL. "
            "By default a deterministic fake provider is used (no API cost)."
        )
    )
    parser.add_argument(
        "description",
        nargs="*",
        help="Project description. If omitted, you are prompted for it.",
    )
    parser.add_argument(
        "--real",
        action="store_true",
        help="Call the configured OpenAI-compatible API instead of the fake provider.",
    )
    parser.add_argument("--project-name", help="Project name (defaults to the description).")
    parser.add_argument(
        "--approval-mode",
        choices=("AUTOMATIC", "MANUAL"),
        help="Approval mode stored on the run (default: APPROVAL_MODE from .env).",
    )
    parser.add_argument(
        "--email",
        default="demo@architectai.local",
        help="Owner account used for the run (created if missing).",
    )
    parser.add_argument(
        "--json-out",
        help="Optional path where the full workflow report is written as JSON.",
    )
    return parser


def _make_provider(use_real: bool):
    if not use_real:
        return FakeProvider()

    from openai import OpenAI

    from backend.project_workflow_v2 import OpenAICompatibleProvider

    settings = get_settings()
    if not settings.openai_api_key:
        raise SystemExit("OPENAI_API_KEY is not configured in .env.")
    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
    )
    return OpenAICompatibleProvider(client, settings.llm_model)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    description = " ".join(args.description).strip()
    if not description:
        try:
            description = input("Describe your project: ").strip()
        except EOFError:
            description = ""
    if not description:
        print("A non-empty project description is required.", file=sys.stderr)
        return 2

    provider = _make_provider(args.real)
    try:
        outcome = start_run(
            description=description,
            provider=provider,
            project_name=args.project_name,
            user_email=args.email,
            approval_mode=args.approval_mode,
        )
    except Exception as error:  # noqa: BLE001 - CLI boundary
        print(f"Run failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1

    report = outcome.summary
    print(f"run_id:      {outcome.run_id}")
    print(f"project_id:  {outcome.project_id}")
    print(f"status:      {report.status}")
    print(f"stages:      {report.completed_stages}/7 completed")
    if report.paused_for:
        print(f"paused_for:  {report.paused_for}")
    if report.error:
        print(f"error:       {report.error}", file=sys.stderr)

    if args.json_out:
        payload = {
            "run_id": str(outcome.run_id),
            "project_id": str(outcome.project_id),
            "status": report.status,
            "completed_stages": report.completed_stages,
            "paused_for": report.paused_for,
            "error": report.error,
        }
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        print(f"report:      {args.json_out}")

    return 0 if report.status == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
