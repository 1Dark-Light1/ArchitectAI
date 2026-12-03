import argparse
import json
import os
import sys

from openai import OpenAI, OpenAIError

from .workflow_engine import LLMProvider, WorkflowExecutionError, run_workflow


DEFAULT_MODEL = "Qwen/Qwen2.5-3B-Instruct-AWQ"
DEFAULT_BASE_URL = "http://localhost:8000/v1/"


class OpenAICompatibleProvider:
    """Adapter between the workflow's provider-neutral interface and OpenAI SDK."""

    def __init__(self, client: OpenAI, model: str):
        self.client = client
        self.model = model

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
    ) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            max_tokens=max_tokens,
        )
        content = response.choices[0].message.content
        if not content or not content.strip():
            raise RuntimeError("The model returned an empty response.")
        return content


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=(
            "Run the modular seven-stage ArchitectAI workflow "
            "(three sequential substages per stage)."
        )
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
        help="OpenAI-compatible API URL (default: %(default)s)",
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

    try:
        client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY", "not-needed"),
            base_url=args.base_url,
        )
        provider = OpenAICompatibleProvider(client, args.model)
    except Exception as error:
        print(
            "Could not initialize the LLM provider "
            f"({type(error).__name__}). Check the API URL and credential configuration.",
            file=sys.stderr,
        )
        return 1

    try:
        report = run_workflow(provider, project_description)
    except (WorkflowExecutionError, OpenAIError, OSError, ValueError) as error:
        print(f"Workflow failed: {error}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            report.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
    )
    if report.status.value == "needs_review":
        print("Workflow paused: review findings before continuing.", file=sys.stderr)
        return 2
    if report.status.value == "failed":
        print("Workflow failed before completion.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
