"""Run lifecycle CLI: status, approve, reject, resume, edit, recover, cancel."""

from __future__ import annotations

import argparse
import json
import sys
import uuid

from sqlalchemy import select

from backend.app.cli.run_once import _make_provider
from backend.app.db.models import WorkflowStageExecution
from backend.app.db.repositories import results
from backend.app.db.session import session_scope
from backend.app.services.lifecycle_service import (
    approve_stage,
    edit_stage_result,
    regenerate_stage,
    reject_stage,
)
from backend.app.services.recovery_service import cancel_run, recover_interrupted_runs
from backend.app.services.run_service import resume_run


def _parse_run_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as error:
        raise SystemExit(f"Invalid run id: {value}") from error


def _cmd_status(args: argparse.Namespace) -> int:
    with session_scope() as session:
        from backend.app.db.repositories import runs

        run = runs.get_run(session, _parse_run_id(args.run_id))
        if run is None:
            print("Run not found.", file=sys.stderr)
            return 1
        stages = list(
            session.scalars(
                select(WorkflowStageExecution)
                .where(WorkflowStageExecution.workflow_run_id == run.id)
                .order_by(WorkflowStageExecution.execution_order)
            )
        )
        payload = {
            "run_id": str(run.id),
            "status": run.status,
            "approval_mode": run.approval_mode,
            "pause_reason": run.pause_reason,
            "error": run.error_message,
            "stages": [
                {
                    "stage_key": stage.stage_key,
                    "status": stage.status,
                    "approval_status": stage.approval_status,
                    "approval_comment": stage.approval_comment,
                    "revision": stage.execution_revision,
                    "version": (
                        results.current_version(session, stage).version
                        if results.current_version(session, stage)
                        else None
                    ),
                }
                for stage in stages
            ],
        }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def _cmd_approve(args: argparse.Namespace) -> int:
    approve_stage(
        _parse_run_id(args.run_id),
        args.stage,
        comment=args.comment,
        user_email=args.email,
    )
    print("approved")
    return 0


def _cmd_reject(args: argparse.Namespace) -> int:
    reject_stage(
        _parse_run_id(args.run_id),
        args.stage,
        comment=args.comment,
        user_email=args.email,
    )
    print("rejected")
    return 0


def _cmd_resume(args: argparse.Namespace) -> int:
    outcome = resume_run(_parse_run_id(args.run_id), _make_provider(args.real))
    print(
        f"status={outcome.status} completed={outcome.completed_stages}/7 "
        f"paused_for={outcome.paused_for}"
    )
    if outcome.error:
        print(f"error: {outcome.error}", file=sys.stderr)
    return 0 if outcome.status == "COMPLETED" else 1


def _cmd_edit(args: argparse.Namespace) -> int:
    with open(args.file, encoding="utf-8") as handle:
        payload = json.load(handle)
    result = edit_stage_result(
        _parse_run_id(args.run_id),
        args.stage,
        payload,
        provider=_make_provider(args.real),
        comment=args.comment,
        user_email=args.email,
    )
    print(
        f"status={result.status.value} validation={result.validation_outcome.value} "
        f"version={result.version}"
    )
    return 0 if result.validation_outcome.value == "passed" else 1


def _cmd_regenerate(args: argparse.Namespace) -> int:
    outcome = regenerate_stage(
        _parse_run_id(args.run_id),
        args.stage,
        provider=_make_provider(args.real) if args.resume else None,
    )
    if outcome is None:
        print("regeneration requested; run `resume` to execute it")
        return 0
    print(
        f"status={outcome.status} completed={outcome.completed_stages}/7 "
        f"paused_for={outcome.paused_for}"
    )
    return 0 if outcome.status == "COMPLETED" else 1


def _cmd_recover(args: argparse.Namespace) -> int:
    recovered = recover_interrupted_runs(stale_after_seconds=args.stale_seconds)
    print(json.dumps([str(run_id) for run_id in recovered], indent=2))
    return 0


def _cmd_cancel(args: argparse.Namespace) -> int:
    cancel_run(_parse_run_id(args.run_id))
    print("cancelled")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ArchitectAI run lifecycle")
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", help="Show run, stage and approval state")
    status.add_argument("--run-id", required=True)
    status.set_defaults(func=_cmd_status)

    approve = sub.add_parser("approve", help="Approve a stage awaiting review")
    approve.add_argument("--run-id", required=True)
    approve.add_argument("--stage", required=True)
    approve.add_argument("--comment")
    approve.add_argument("--email", default="demo@architectai.local")
    approve.set_defaults(func=_cmd_approve)

    reject = sub.add_parser("reject", help="Reject a stage result (comment required)")
    reject.add_argument("--run-id", required=True)
    reject.add_argument("--stage", required=True)
    reject.add_argument("--comment", required=True)
    reject.add_argument("--email", default="demo@architectai.local")
    reject.set_defaults(func=_cmd_reject)

    resume = sub.add_parser("resume", help="Continue a paused run")
    resume.add_argument("--run-id", required=True)
    resume.add_argument("--real", action="store_true")
    resume.set_defaults(func=_cmd_resume)

    edit = sub.add_parser("edit", help="Edit a stage result and re-validate it")
    edit.add_argument("--run-id", required=True)
    edit.add_argument("--stage", required=True)
    edit.add_argument("--file", required=True, help="JSON payload for the stage output")
    edit.add_argument("--comment")
    edit.add_argument("--email", default="demo@architectai.local")
    edit.add_argument("--real", action="store_true")
    edit.set_defaults(func=_cmd_edit)

    regenerate = sub.add_parser("regenerate", help="Reset a rejected/failed stage")
    regenerate.add_argument("--run-id", required=True)
    regenerate.add_argument("--stage", required=True)
    regenerate.add_argument("--resume", action="store_true")
    regenerate.add_argument("--real", action="store_true")
    regenerate.set_defaults(func=_cmd_regenerate)

    recover = sub.add_parser("recover", help="Mark crashed runs as interrupted")
    recover.add_argument("--stale-seconds", type=int, default=120)
    recover.set_defaults(func=_cmd_recover)

    cancel = sub.add_parser("cancel", help="Cancel an active run")
    cancel.add_argument("--run-id", required=True)
    cancel.set_defaults(func=_cmd_cancel)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
