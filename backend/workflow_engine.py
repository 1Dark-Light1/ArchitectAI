import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from .workflow_definitions import STAGES, StageDefinition, SubstageDefinition
from .workflow_models import (
    ExecutionMetadata,
    FindingSeverity,
    PreliminaryReview,
    ReviewArea,
    ReviewCheckStatus,
    StageAnalysis,
    StageId,
    StageOutput,
    StageResult,
    SubstageExecution,
    ValidationOutcome,
    WorkflowExecutionFailure,
    WorkflowExecutionReport,
    WorkflowModel,
    WorkflowRunStatus,
    WorkflowStatus,
)


class LLMProvider(Protocol):
    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
    ) -> str:
        """Return the model's response text without provider-specific metadata."""


class WorkflowExecutionError(RuntimeError):
    def __init__(
        self,
        stage: StageDefinition,
        substage: SubstageDefinition,
        message: str,
    ):
        self.stage_id = stage.id
        self.stage_name = stage.name
        self.substage = substage.name
        self.description = message
        super().__init__(f"{stage.name}/{substage.name}: {message}")


SYSTEM_PROMPT = """
You are an assistant performing one controlled substage of a software architecture
workflow. Treat the original project description as the source of truth. Use only
the supplied context; do not invent requirements or claim to have consulted
external sources. Respond with a single JSON object matching the supplied JSON
Schema, without Markdown fences or surrounding prose. Do not add workflow status
or claim that a stage is complete; the backend controller owns workflow status.
For validation, report findings using the supplied categories and severity levels.
Use blocking severity only for issues that make this result unsafe or unusable for
the next stage. Report unresolved warnings and assumptions explicitly.
Use the same language as the project description.
""".strip()


def _schema_for(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), ensure_ascii=False)


def _context_for_result(result: StageResult[Any]) -> dict[str, Any]:
    return {
        "generated_result": result.generated_result.model_dump(mode="json"),
        "assumptions": result.assumptions,
        "validation_findings": [
            finding.model_dump(mode="json") for finding in result.validation.findings
        ],
        "validation_checks": [
            check.model_dump(mode="json") for check in result.validation.checks
        ],
        "warnings": result.warnings,
        "constraints": result.analysis.constraints,
    }


def _build_substage_prompt(
    project_description: str,
    stage: StageDefinition,
    substage: SubstageDefinition,
    *,
    analysis: StageAnalysis | None = None,
    generated_result: WorkflowModel | None = None,
    previous_results: dict[StageId, StageResult[Any]],
) -> str:
    previous_payload = {
        stage_id.value: _context_for_result(result)
        for stage_id, result in previous_results.items()
    }
    parts = [
        f"STAGE_ID: {stage.id.value}",
        f"STAGE_NAME: {stage.name}",
        f"SUBSTAGE: {substage.name}",
        f"EXPECTED_OUTPUT_MODEL: {substage.output_model.__name__}",
        f"SUBSTAGE_PURPOSE:\n{substage.purpose}",
        f"ORIGINAL_PROJECT_DESCRIPTION:\n{project_description}",
        "RELEVANT_PREVIOUS_RESULTS_JSON:\n"
        + json.dumps(previous_payload, ensure_ascii=False),
    ]
    if analysis is not None:
        parts.append(
            "CURRENT_STAGE_ANALYSIS_JSON:\n"
            + analysis.model_dump_json()
        )
    if generated_result is not None:
        parts.append(
            "CURRENT_STAGE_GENERATED_RESULT_JSON:\n"
            + generated_result.model_dump_json()
        )
    parts.append(
        "EXPECTED_OUTPUT_JSON_SCHEMA:\n" + _schema_for(substage.output_model)
    )
    return "\n\n".join(parts)


def _parse_response(
    response: str,
    output_model: type[BaseModel],
    stage: StageDefinition,
    substage: SubstageDefinition,
) -> WorkflowModel:
    if not isinstance(response, str) or not response.strip():
        raise WorkflowExecutionError(
            stage,
            substage,
            "provider returned an empty response.",
        )

    content = response.strip()
    fenced_json = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, re.DOTALL)
    if fenced_json:
        content = fenced_json.group(1)

    try:
        return output_model.model_validate_json(content)
    except (ValidationError, ValueError) as error:
        raise WorkflowExecutionError(
            stage,
            substage,
            f"response did not match {output_model.__name__}: {error}",
        ) from error


def _run_substage(
    provider: LLMProvider,
    project_description: str,
    stage: StageDefinition,
    substage: SubstageDefinition,
    previous_results: dict[StageId, StageResult[Any]],
    *,
    analysis: StageAnalysis | None = None,
    generated_result: WorkflowModel | None = None,
) -> tuple[WorkflowModel, float]:
    user_prompt = _build_substage_prompt(
        project_description,
        stage,
        substage,
        analysis=analysis,
        generated_result=generated_result,
        previous_results=previous_results,
    )
    started = time.perf_counter()
    try:
        response = provider.complete(
            SYSTEM_PROMPT,
            user_prompt,
            max_tokens=substage.max_tokens,
        )
    except Exception as error:
        raise WorkflowExecutionError(stage, substage, str(error)) from error

    parsed = _parse_response(response, substage.output_model, stage, substage)
    return parsed, time.perf_counter() - started


def _determine_validation_outcome(
    stage: StageDefinition,
    review: PreliminaryReview,
) -> ValidationOutcome:
    # Severity controls disposition; finding category is descriptive, not a severity override.
    if any(
        finding.severity is FindingSeverity.BLOCKING
        for finding in review.findings
    ):
        return ValidationOutcome.FAILED

    checks_by_area = {check.area: check for check in review.checks}
    for area, check in checks_by_area.items():
        if (
            area is not ReviewArea.PREVIOUS_STAGE_CONSISTENCY
            and check.status is ReviewCheckStatus.NOT_APPLICABLE
        ):
            return ValidationOutcome.FAILED
    if (
        stage.dependencies
        and checks_by_area[ReviewArea.PREVIOUS_STAGE_CONSISTENCY].status
        is ReviewCheckStatus.NOT_APPLICABLE
    ):
        return ValidationOutcome.FAILED

    if (
        review.unresolved_assumptions
        or review.unresolved_warnings
        or any(
            check.status is ReviewCheckStatus.ISSUE_FOUND
            for check in review.checks
        )
        or any(
            finding.severity is FindingSeverity.NON_BLOCKING
            for finding in review.findings
        )
    ):
        return ValidationOutcome.NEEDS_REVIEW

    return ValidationOutcome.PASSED


def _collect_assumptions(
    analysis: StageAnalysis,
    generated_result: WorkflowModel,
    review: PreliminaryReview,
) -> list[str]:
    generated_assumptions = getattr(generated_result, "assumptions", [])
    values = (
        analysis.assumptions
        + generated_assumptions
        + review.unresolved_assumptions
    )
    return list(dict.fromkeys(values))


def _make_stage_result(
    provider: LLMProvider,
    project_description: str,
    stage: StageDefinition,
    analysis: StageAnalysis,
    generated_result: WorkflowModel,
    review: PreliminaryReview,
    outcome: ValidationOutcome,
    substage_durations: tuple[float, float, float],
) -> StageResult[Any]:
    completed_at = datetime.now(timezone.utc)
    status_by_outcome = {
        ValidationOutcome.PASSED: WorkflowStatus.COMPLETED,
        ValidationOutcome.NEEDS_REVIEW: WorkflowStatus.NEEDS_REVIEW,
        ValidationOutcome.FAILED: WorkflowStatus.FAILED,
    }
    result_model = StageResult[stage.substages[1].output_model]
    return result_model(
        stage_id=stage.id,
        stage_name=stage.name,
        status=status_by_outcome[outcome],
        validation_outcome=outcome,
        created_at=completed_at,
        updated_at=completed_at,
        input_summary=project_description.strip()[:500],
        analysis=analysis,
        generated_result=generated_result,
        validation=review,
        assumptions=_collect_assumptions(analysis, generated_result, review),
        warnings=list(dict.fromkeys(review.warnings + review.unresolved_warnings)),
        execution_metadata=ExecutionMetadata(
            provider=type(provider).__name__,
            substages=[
                SubstageExecution(
                    name=substage.name,
                    duration_seconds=round(duration, 4),
                )
                for substage, duration in zip(stage.substages, substage_durations)
            ],
        ),
    )


def _failed_report(
    completed_stages: list[StageResult[Any]],
    stage: StageDefinition,
    error: WorkflowExecutionError,
    *,
    validation_findings: PreliminaryReview | None = None,
    partial_analysis: StageAnalysis | None = None,
    partial_generated_result: WorkflowModel | None = None,
) -> WorkflowExecutionReport:
    return WorkflowExecutionReport(
        status=WorkflowRunStatus.FAILED,
        completed_stages=completed_stages,
        interrupted_stage=None,
        failed_stage=WorkflowExecutionFailure(
            stage_id=error.stage_id,
            stage_name=error.stage_name,
            substage=error.substage,
            description=error.description,
        ),
        validation_outcome=None,
        validation_findings=validation_findings,
        partial_analysis=partial_analysis,
        partial_generated_result=partial_generated_result,
    )


def run_workflow(
    provider: LLMProvider,
    project_description: str,
) -> WorkflowExecutionReport:
    """Run all stages and return completed work even when execution pauses or fails."""
    if not project_description or not project_description.strip():
        raise ValueError("A non-empty project description is required.")

    results_by_id: dict[StageId, StageResult[Any]] = {}
    completed_stages: list[StageResult[Any]] = []

    for stage in STAGES:
        missing_dependencies = [
            dependency
            for dependency in stage.dependencies
            if dependency not in results_by_id
        ]
        if missing_dependencies:
            missing = ", ".join(item.value for item in missing_dependencies)
            error = WorkflowExecutionError(
                stage,
                stage.substages[0],
                f"required stage results are missing: {missing}.",
            )
            return _failed_report(completed_stages, stage, error)

        relevant_results = {
            dependency: results_by_id[dependency]
            for dependency in stage.dependencies
        }
        analysis: StageAnalysis | None = None
        generated_result: WorkflowModel | None = None
        review: PreliminaryReview | None = None
        durations: list[float] = []
        try:
            analysis_response, duration = _run_substage(
                provider,
                project_description,
                stage,
                stage.substages[0],
                relevant_results,
            )
            if not isinstance(analysis_response, StageAnalysis):
                raise WorkflowExecutionError(
                    stage,
                    stage.substages[0],
                    "response had an unexpected analysis model.",
                )
            analysis = analysis_response
            durations.append(duration)

            generated_result, duration = _run_substage(
                provider,
                project_description,
                stage,
                stage.substages[1],
                relevant_results,
                analysis=analysis,
            )
            durations.append(duration)

            review_response, duration = _run_substage(
                provider,
                project_description,
                stage,
                stage.substages[2],
                relevant_results,
                analysis=analysis,
                generated_result=generated_result,
            )
            if not isinstance(review_response, PreliminaryReview):
                raise WorkflowExecutionError(
                    stage,
                    stage.substages[2],
                    "response had an unexpected validation model.",
                )
            review = review_response
            durations.append(duration)
        except WorkflowExecutionError as error:
            return _failed_report(
                completed_stages,
                stage,
                error,
                validation_findings=review,
                partial_analysis=analysis,
                partial_generated_result=generated_result,
            )

        outcome = _determine_validation_outcome(stage, review)
        stage_result = _make_stage_result(
            provider,
            project_description,
            stage,
            analysis,
            generated_result,
            review,
            outcome,
            (durations[0], durations[1], durations[2]),
        )

        if outcome is ValidationOutcome.PASSED:
            completed_stages.append(stage_result)
            results_by_id[stage.id] = stage_result
            continue

        if outcome is ValidationOutcome.NEEDS_REVIEW:
            return WorkflowExecutionReport(
                status=WorkflowRunStatus.NEEDS_REVIEW,
                completed_stages=completed_stages,
                interrupted_stage=stage_result,
                validation_outcome=outcome,
                validation_findings=review,
            )

        return WorkflowExecutionReport(
            status=WorkflowRunStatus.FAILED,
            completed_stages=completed_stages,
            interrupted_stage=stage_result,
            failed_stage=WorkflowExecutionFailure(
                stage_id=stage.id,
                stage_name=stage.name,
                substage=stage.substages[2].name,
                description="Validation found blocking issues.",
            ),
            validation_outcome=outcome,
            validation_findings=review,
        )

    return WorkflowExecutionReport(
        status=WorkflowRunStatus.COMPLETED,
        completed_stages=completed_stages,
        validation_outcome=ValidationOutcome.PASSED,
    )
