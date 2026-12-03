import copy
import sys
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from pydantic import ValidationError

from . import project_workflow_v2
from .workflow_definitions import STAGES
from .workflow_engine import LLMProvider, run_workflow
from .workflow_models import (
    ApiDesignOutput,
    ArchitectureDesignOutput,
    DatabaseDesignOutput,
    DevelopmentPlanOutput,
    DatabaseRelationship,
    FindingCategory,
    FindingSeverity,
    ProjectAnalysisOutput,
    ReviewArea,
    SecurityAnalysisOutput,
    StageAnalysis,
    StageId,
    TechnologySelectionOutput,
    ValidationOutcome,
    WorkflowRunStatus,
    WorkflowStatus,
)
from .project_workflow_v2 import OpenAICompatibleProvider


OUTPUT_PAYLOADS: dict[str, dict[str, Any]] = {
    "StageAnalysis": {
        "summary": "Analysis summary",
    },
    "ProjectAnalysisOutput": {
        "project_overview": "A test project",
        "project_type": "web application",
        "purpose": "Test workflow output",
        "complexity_assessment": "low",
    },
    "TechnologySelectionOutput": {
        "technologies": [
            {
                "category": "frontend",
                "recommended": "Example UI",
                "description": "A suitable frontend",
                "rationale": "Fits the requirements",
            }
        ],
        "overall_justification": "Fits the stated requirements",
    },
    "ArchitectureDesignOutput": {
        "architectural_style": "modular monolith",
        "components": [
            {
                "id": "application",
                "name": "Application",
                "responsibility": "Serve the project features",
            }
        ],
    },
    "DatabaseDesignOutput": {
        "database_technology": "PostgreSQL",
        "entities": [
            {
                "name": "Project",
                "purpose": "Store project data",
                "fields": [{"name": "id", "data_type": "UUID", "primary_key": True}],
            }
        ],
    },
    "ApiDesignOutput": {
        "style": "REST",
        "base_path": "/api",
        "endpoints": [
            {
                "method": "GET",
                "path": "/projects",
                "purpose": "List accessible projects",
                "response_schema": {"type": "array"},
                "status_codes": [200],
                "authentication": "Required",
                "authorization": "Project member",
            }
        ],
    },
    "SecurityAnalysisOutput": {
        "assessment_summary": "Review the application data and access boundaries.",
    },
    "DevelopmentPlanOutput": {
        "phases": [
            {
                "name": "Foundation",
                "outcome": "Working project skeleton",
                "tasks": [
                    {
                        "title": "Create the application",
                        "description": "Set up the initial application structure.",
                    }
                ],
            }
        ],
        "recommended_implementation_order": ["Foundation"],
        "testing_strategy": ["Add tests for core requirements"],
        "minimum_hardware": {
            "cpu": "2 cores",
            "memory": "4 GB",
            "storage": "20 GB",
        },
        "recommended_hardware": {
            "cpu": "4 cores",
            "memory": "8 GB",
            "storage": "50 GB",
        },
    },
    "PreliminaryReview": {
        "summary": "No blocking issues found.",
    },
}


class RecordingProvider(LLMProvider):
    def __init__(
        self,
        *,
        review_overrides: dict[StageId, dict[str, Any]] | None = None,
        output_overrides: dict[tuple[StageId, str], dict[str, Any]] | None = None,
        analysis_overrides: dict[StageId, dict[str, Any]] | None = None,
        fail_at: tuple[StageId, str] | None = None,
    ):
        self.prompts: list[str] = []
        self.review_overrides = review_overrides or {}
        self.output_overrides = output_overrides or {}
        self.analysis_overrides = analysis_overrides or {}
        self.fail_at = fail_at

    def complete(self, system_prompt: str, user_prompt: str, *, max_tokens: int) -> str:
        self.prompts.append(user_prompt)
        stage_id = StageId(
            user_prompt.split("STAGE_ID: ", 1)[1].splitlines()[0]
        )
        substage = user_prompt.split("SUBSTAGE: ", 1)[1].splitlines()[0]
        if self.fail_at == (stage_id, substage):
            raise RuntimeError("simulated provider failure")

        model_name = user_prompt.split("EXPECTED_OUTPUT_MODEL: ", 1)[1].splitlines()[0]
        payload = copy.deepcopy(OUTPUT_PAYLOADS[model_name])
        if substage == "validation":
            payload["checks"] = [
                {
                    "area": area.value,
                    "status": (
                        "not_applicable"
                        if stage_id is StageId.PROJECT_ANALYSIS
                        and area is ReviewArea.PREVIOUS_STAGE_CONSISTENCY
                        else "clear"
                    ),
                }
                for area in ReviewArea
            ]
            payload.update(self.review_overrides.get(stage_id, {}))
        elif substage == "analysis":
            payload.update(self.analysis_overrides.get(stage_id, {}))
        else:
            payload.update(self.output_overrides.get((stage_id, substage), {}))
        return json.dumps(payload)


def json_section(prompt: str, marker: str) -> dict[str, Any]:
    start = prompt.index(marker) + len(marker)
    end = prompt.find("\n\n", start)
    return json.loads(prompt[start:end])


class WorkflowArchitectureTests(unittest.TestCase):
    def test_exactly_seven_stages_and_three_ordered_substages(self):
        self.assertEqual(len(STAGES), 7)
        self.assertEqual(
            [stage.id for stage in STAGES],
            [
                StageId.PROJECT_ANALYSIS,
                StageId.TECHNOLOGY_SELECTION,
                StageId.ARCHITECTURE_DESIGN,
                StageId.DATABASE_DESIGN,
                StageId.API_DESIGN,
                StageId.SECURITY_ANALYSIS,
                StageId.DEVELOPMENT_PLAN,
            ],
        )
        for stage in STAGES:
            self.assertEqual(
                [substage.name for substage in stage.substages],
                ["analysis", "generation", "validation"],
            )

    def test_dependencies_are_explicit_and_match_stage_order(self):
        self.assertEqual(STAGES[0].dependencies, ())
        self.assertEqual(STAGES[1].dependencies, (StageId.PROJECT_ANALYSIS,))
        self.assertEqual(
            STAGES[2].dependencies,
            (StageId.PROJECT_ANALYSIS, StageId.TECHNOLOGY_SELECTION),
        )
        self.assertEqual(
            STAGES[3].dependencies,
            (
                StageId.PROJECT_ANALYSIS,
                StageId.TECHNOLOGY_SELECTION,
                StageId.ARCHITECTURE_DESIGN,
            ),
        )
        self.assertEqual(
            STAGES[4].dependencies,
            (
                StageId.PROJECT_ANALYSIS,
                StageId.ARCHITECTURE_DESIGN,
                StageId.DATABASE_DESIGN,
            ),
        )
        self.assertEqual(
            STAGES[5].dependencies,
            (
                StageId.PROJECT_ANALYSIS,
                StageId.ARCHITECTURE_DESIGN,
                StageId.DATABASE_DESIGN,
                StageId.API_DESIGN,
            ),
        )
        self.assertEqual(
            STAGES[6].dependencies,
            tuple(stage.id for stage in STAGES[:6]),
        )

    def test_validation_passed_allows_the_next_stage(self):
        provider = RecordingProvider()
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(report.validation_outcome, ValidationOutcome.PASSED)
        self.assertEqual(len(report.completed_stages), 7)
        self.assertEqual(len(provider.prompts), 21)
        self.assertTrue(
            any("STAGE_ID: technology_selection" in prompt for prompt in provider.prompts)
        )

    def test_needs_review_pauses_before_the_next_stage(self):
        provider = RecordingProvider(
            review_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "unresolved_warnings": ["Confirm the user roles."]
                }
            }
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.NEEDS_REVIEW)
        self.assertEqual(report.validation_outcome, ValidationOutcome.NEEDS_REVIEW)
        self.assertEqual(len(provider.prompts), 3)
        self.assertEqual(report.completed_stages, [])
        self.assertEqual(report.interrupted_stage.status, WorkflowStatus.NEEDS_REVIEW)
        self.assertEqual(report.interrupted_stage.warnings, ["Confirm the user roles."])
        self.assertFalse(
            any("STAGE_ID: technology_selection" in prompt for prompt in provider.prompts)
        )

    def test_needs_review_preserves_prior_stages_and_blocks_next_main_stage(self):
        provider = RecordingProvider(
            review_overrides={
                StageId.DATABASE_DESIGN: {
                    "findings": [
                        {
                            "category": "other",
                            "severity": "non_blocking",
                            "description": "Confirm the relationship cardinality.",
                        }
                    ]
                }
            }
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.NEEDS_REVIEW)
        self.assertEqual(
            [result.stage_id for result in report.completed_stages],
            [
                StageId.PROJECT_ANALYSIS,
                StageId.TECHNOLOGY_SELECTION,
                StageId.ARCHITECTURE_DESIGN,
            ],
        )
        self.assertEqual(report.interrupted_stage.stage_id, StageId.DATABASE_DESIGN)
        self.assertEqual(report.interrupted_stage.status, WorkflowStatus.NEEDS_REVIEW)
        self.assertEqual(
            report.validation_findings.findings[0].description,
            "Confirm the relationship cardinality.",
        )
        self.assertEqual(len(provider.prompts), 12)
        self.assertFalse(
            any("STAGE_ID: api_design" in prompt for prompt in provider.prompts)
        )

    def test_blocking_validation_failure_pauses_and_exposes_findings(self):
        provider = RecordingProvider(
            review_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "findings": [
                        {
                            "category": "contradiction",
                            "severity": "informational",
                            "description": "There may be a minor naming ambiguity.",
                        },
                        {
                            "category": "completeness",
                            "severity": "blocking",
                            "description": "A required core feature is missing.",
                        }
                    ]
                }
            }
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.validation_outcome, ValidationOutcome.FAILED)
        self.assertEqual(report.failed_stage.stage_id, StageId.PROJECT_ANALYSIS)
        self.assertEqual(report.failed_stage.substage, "validation")
        self.assertEqual(len(report.validation_findings.findings), 2)
        self.assertEqual(
            report.validation_findings.findings[0].severity,
            FindingSeverity.INFORMATIONAL,
        )
        self.assertEqual(report.interrupted_stage.status, WorkflowStatus.FAILED)
        self.assertFalse(
            any("STAGE_ID: technology_selection" in prompt for prompt in provider.prompts)
        )

    def test_serious_contradiction_is_never_automatically_accepted(self):
        provider = RecordingProvider(
            review_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "findings": [
                        {
                            "category": "contradiction",
                            "severity": "blocking",
                            "description": "The proposed result conflicts with a core requirement.",
                        }
                    ]
                }
            }
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertNotEqual(report.validation_outcome, ValidationOutcome.PASSED)
        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.completed_stages, [])

    def test_informational_important_category_does_not_block_progression(self):
        finding = {
            "category": "contradiction",
            "severity": "informational",
            "description": "A naming ambiguity may be worth clarifying.",
        }
        report = run_workflow(
            RecordingProvider(
                review_overrides={
                    StageId.PROJECT_ANALYSIS: {"findings": [finding]}
                }
            ),
            "Build an event planning web application.",
        )

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(report.validation_outcome, ValidationOutcome.PASSED)
        self.assertEqual(
            report.completed_stages[0].validation.findings[0].severity,
            FindingSeverity.INFORMATIONAL,
        )

    def test_review_with_only_informational_findings_passes_and_preserves_them(self):
        findings = [
            {
                "category": "completeness",
                "severity": "informational",
                "description": "A nonessential section could include more detail.",
            },
            {
                "category": "security",
                "severity": "informational",
                "description": "Consider reviewing rate limits at deployment.",
            },
        ]
        report = run_workflow(
            RecordingProvider(
                review_overrides={
                    StageId.PROJECT_ANALYSIS: {"findings": findings}
                }
            ),
            "Build an event planning web application.",
        )

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(
            len(report.completed_stages[0].validation.findings),
            2,
        )

    def test_non_blocking_finding_requires_review_not_failure(self):
        report = run_workflow(
            RecordingProvider(
                review_overrides={
                    StageId.PROJECT_ANALYSIS: {
                        "findings": [
                            {
                                "category": "other",
                                "severity": "non_blocking",
                                "description": "A detail needs human confirmation.",
                            }
                        ]
                    }
                }
            ),
            "Build an event planning web application.",
        )

        self.assertEqual(report.status, WorkflowRunStatus.NEEDS_REVIEW)
        self.assertEqual(report.validation_outcome, ValidationOutcome.NEEDS_REVIEW)

    def test_generation_receives_the_current_analysis(self):
        marker = "analysis-context-marker"
        provider = RecordingProvider(
            analysis_overrides={
                StageId.PROJECT_ANALYSIS: {"summary": marker}
            }
        )
        run_workflow(provider, "Build an event planning web application.")

        generation_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: project_analysis" in prompt
            and "SUBSTAGE: generation" in prompt
        )
        self.assertIn("CURRENT_STAGE_ANALYSIS_JSON:", generation_prompt)
        self.assertIn(marker, generation_prompt)

    def test_validation_receives_analysis_and_generated_result(self):
        provider = RecordingProvider(
            analysis_overrides={
                StageId.PROJECT_ANALYSIS: {"summary": "validation-analysis-marker"}
            }
        )
        run_workflow(provider, "Build an event planning web application.")

        validation_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: project_analysis" in prompt
            and "SUBSTAGE: validation" in prompt
        )
        self.assertIn("CURRENT_STAGE_ANALYSIS_JSON:", validation_prompt)
        self.assertIn("validation-analysis-marker", validation_prompt)
        generated = json_section(
            validation_prompt,
            "CURRENT_STAGE_GENERATED_RESULT_JSON:\n",
        )
        self.assertEqual(generated["project_overview"], "A test project")

    def test_assumptions_and_constraints_are_preserved_for_dependencies(self):
        provider = RecordingProvider(
            analysis_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "constraints": ["constraint-context-marker"]
                }
            },
            review_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "findings": [
                        {
                            "category": "security",
                            "severity": "informational",
                            "description": "Review rate limits if public access is enabled.",
                        }
                    ]
                }
            },
            output_overrides={
                (
                    StageId.PROJECT_ANALYSIS,
                    "generation",
                ): {"assumptions": ["assumption-context-marker"]}
            },
        )
        run_workflow(provider, "Build an event planning web application.")

        technology_analysis_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: technology_selection" in prompt
            and "SUBSTAGE: analysis" in prompt
        )
        context = json_section(
            technology_analysis_prompt,
            "RELEVANT_PREVIOUS_RESULTS_JSON:\n",
        )
        project_analysis = context["project_analysis"]
        self.assertEqual(
            project_analysis["assumptions"],
            ["assumption-context-marker"],
        )
        self.assertEqual(
            project_analysis["constraints"],
            ["constraint-context-marker"],
        )
        self.assertEqual(
            project_analysis["validation_findings"][0]["category"],
            "security",
        )
        self.assertEqual(len(project_analysis["validation_checks"]), 5)
        self.assertEqual(project_analysis["warnings"], [])

    def test_validation_without_all_review_checks_fails_instead_of_passing(self):
        provider = RecordingProvider(
            review_overrides={
                StageId.PROJECT_ANALYSIS: {"checks": []}
            }
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.failed_stage.substage, "validation")
        self.assertEqual(report.completed_stages, [])

    def test_validation_warnings_are_preserved_in_paused_report(self):
        warning = "Review the uncertain deployment target."
        report = run_workflow(
            RecordingProvider(
                review_overrides={
                    StageId.PROJECT_ANALYSIS: {"unresolved_warnings": [warning]}
                }
            ),
            "Build an event planning web application.",
        )

        self.assertEqual(report.validation_findings.unresolved_warnings, [warning])
        self.assertEqual(report.interrupted_stage.validation.unresolved_warnings, [warning])
        self.assertEqual(report.interrupted_stage.warnings, [warning])

    def test_non_blocking_warnings_are_preserved_without_becoming_blocking(self):
        warning = "Consider a cache if measured traffic requires it."
        provider = RecordingProvider(
            review_overrides={
                StageId.PROJECT_ANALYSIS: {"warnings": [warning]}
            }
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(report.completed_stages[0].warnings, [warning])
        technology_analysis_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: technology_selection" in prompt
            and "SUBSTAGE: analysis" in prompt
        )
        context = json_section(
            technology_analysis_prompt,
            "RELEVANT_PREVIOUS_RESULTS_JSON:\n",
        )
        self.assertEqual(context["project_analysis"]["warnings"], [warning])

    def test_later_failure_preserves_successful_stages_and_partial_data(self):
        provider = RecordingProvider(
            fail_at=(StageId.API_DESIGN, "generation"),
            analysis_overrides={
                StageId.API_DESIGN: {"summary": "partial-analysis-marker"}
            },
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(
            [result.stage_id for result in report.completed_stages],
            [
                StageId.PROJECT_ANALYSIS,
                StageId.TECHNOLOGY_SELECTION,
                StageId.ARCHITECTURE_DESIGN,
                StageId.DATABASE_DESIGN,
            ],
        )
        self.assertEqual(report.failed_stage.stage_id, StageId.API_DESIGN)
        self.assertEqual(report.failed_stage.substage, "generation")
        self.assertIn("simulated provider failure", report.failed_stage.description)
        self.assertEqual(report.partial_analysis.summary, "partial-analysis-marker")
        self.assertIsNone(report.partial_generated_result)
        self.assertIsNone(report.validation_outcome)

    def test_failure_during_15th_substage_preserves_four_completed_stages(self):
        provider = RecordingProvider(
            fail_at=(StageId.API_DESIGN, "validation"),
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(len(provider.prompts), 15)
        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(
            [result.stage_id for result in report.completed_stages],
            [
                StageId.PROJECT_ANALYSIS,
                StageId.TECHNOLOGY_SELECTION,
                StageId.ARCHITECTURE_DESIGN,
                StageId.DATABASE_DESIGN,
            ],
        )
        self.assertEqual(report.failed_stage.stage_id, StageId.API_DESIGN)
        self.assertEqual(report.failed_stage.substage, "validation")
        self.assertEqual(report.failed_stage.description, "simulated provider failure")
        self.assertIsNone(report.validation_outcome)
        self.assertIsNotNone(report.partial_analysis)
        self.assertIsNotNone(report.partial_generated_result)
        self.assertIsNone(report.interrupted_stage)
        self.assertFalse(
            any("STAGE_ID: security_analysis" in prompt for prompt in provider.prompts)
        )

    def test_analysis_execution_failure_has_no_validation_outcome(self):
        report = run_workflow(
            RecordingProvider(fail_at=(StageId.PROJECT_ANALYSIS, "analysis")),
            "Build an event planning web application.",
        )

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.failed_stage.substage, "analysis")
        self.assertIsNone(report.validation_outcome)
        self.assertIsNone(report.partial_analysis)

    def test_generation_execution_failure_has_no_validation_outcome(self):
        report = run_workflow(
            RecordingProvider(fail_at=(StageId.PROJECT_ANALYSIS, "generation")),
            "Build an event planning web application.",
        )

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.failed_stage.substage, "generation")
        self.assertIsNone(report.validation_outcome)
        self.assertIsNotNone(report.partial_analysis)
        self.assertIsNone(report.partial_generated_result)

    def test_validation_execution_failure_has_no_validation_outcome(self):
        report = run_workflow(
            RecordingProvider(fail_at=(StageId.PROJECT_ANALYSIS, "validation")),
            "Build an event planning web application.",
        )

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.failed_stage.substage, "validation")
        self.assertIsNone(report.validation_outcome)
        self.assertIsNotNone(report.partial_analysis)
        self.assertIsNotNone(report.partial_generated_result)
        self.assertIsNone(report.validation_findings)

    def test_stage_is_never_completed_without_a_passed_outcome(self):
        for severity, expected in (
            (FindingSeverity.NON_BLOCKING, WorkflowStatus.NEEDS_REVIEW),
            (FindingSeverity.BLOCKING, WorkflowStatus.FAILED),
        ):
            with self.subTest(severity=severity):
                report = run_workflow(
                    RecordingProvider(
                        review_overrides={
                            StageId.PROJECT_ANALYSIS: {
                                "findings": [
                                    {
                                        "category": "other",
                                        "severity": severity.value,
                                        "description": "A validation finding.",
                                    }
                                ]
                            }
                        }
                    ),
                    "Build an event planning web application.",
                )
                self.assertEqual(report.interrupted_stage.status, expected)
                self.assertNotEqual(
                    report.interrupted_stage.status,
                    WorkflowStatus.COMPLETED,
                )

    def test_essential_stage_schemas_reject_empty_or_invalid_results(self):
        with self.assertRaises(ValidationError):
            TechnologySelectionOutput(
                technologies=[],
                overall_justification="No technology selected.",
            )
        with self.assertRaises(ValidationError):
            ArchitectureDesignOutput(
                architectural_style="monolith",
                components=[
                    {"id": "one", "name": "One", "responsibility": "First"},
                    {"id": "two", "name": "Two", "responsibility": "Second"},
                ],
            )
        with self.assertRaises(ValidationError):
            DatabaseDesignOutput(database_technology="PostgreSQL", entities=[])
        with self.assertRaises(ValidationError):
            DatabaseDesignOutput(
                database_technology="PostgreSQL",
                entities=[
                    {
                        "name": "User",
                        "purpose": "Store account data",
                        "fields": [{"name": "id", "data_type": "UUID"}],
                    }
                ],
                relationships=[
                    DatabaseRelationship(
                        source_entity="User",
                        target_entity="MissingEntity",
                        relationship_type="owns",
                        cardinality="one-to-many",
                    )
                ],
            )
        with self.assertRaises(ValidationError):
            ApiDesignOutput(style="REST", base_path="/api")
        invalid_api = copy.deepcopy(OUTPUT_PAYLOADS["ApiDesignOutput"])
        invalid_api["endpoints"][0]["method"] = "FETCH"
        with self.assertRaises(ValidationError):
            ApiDesignOutput.model_validate(invalid_api)
        with self.assertRaises(ValidationError):
            ApiDesignOutput(
                style="REST",
                base_path="/api",
                endpoints=[
                    {
                        "method": "GET",
                        "path": "/projects",
                        "purpose": "List projects",
                        "authentication": "Required",
                        "authorization": "Member",
                    }
                ],
            )
        api_free_project = ApiDesignOutput(
            style="No API",
            base_path="/",
            not_applicable_reason="This project is a local command-line utility.",
        )
        self.assertEqual(api_free_project.endpoints, [])
        with self.assertRaises(ValidationError):
            SecurityAnalysisOutput()
        with self.assertRaises(ValidationError):
            DevelopmentPlanOutput(
                phases=[],
                recommended_implementation_order=["Foundation"],
                testing_strategy=["Unit tests"],
                minimum_hardware={"cpu": "2 cores", "memory": "4 GB", "storage": "20 GB"},
                recommended_hardware={
                    "cpu": "4 cores",
                    "memory": "8 GB",
                    "storage": "50 GB",
                },
            )

    def test_provider_is_injected_and_malformed_response_is_reported(self):
        class InvalidProvider:
            def complete(self, system_prompt: str, user_prompt: str, *, max_tokens: int):
                return '{"status": "completed"}'

        report = run_workflow(InvalidProvider(), "A project description")

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.failed_stage.stage_id, StageId.PROJECT_ANALYSIS)
        self.assertEqual(report.failed_stage.substage, "analysis")
        self.assertIn("did not match", report.failed_stage.description)

    def test_empty_provider_response_preserves_stage_context_and_message(self):
        class EmptyResponseClient:
            chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: SimpleNamespace(
                        choices=[
                            SimpleNamespace(
                                message=SimpleNamespace(content=None)
                            )
                        ]
                    )
                )
            )

        provider = OpenAICompatibleProvider(EmptyResponseClient(), "mock-model")
        with self.assertRaisesRegex(RuntimeError, "empty response"):
            provider.complete("system", "user", max_tokens=10)

        report = run_workflow(provider, "Build an event planning web application.")
        self.assertEqual(report.failed_stage.stage_id, StageId.PROJECT_ANALYSIS)
        self.assertEqual(report.failed_stage.substage, "analysis")
        self.assertIn("empty response", report.failed_stage.description)
        self.assertNotIn("takes 3 positional", report.failed_stage.description)
        self.assertIsNone(report.validation_outcome)

    def test_cli_client_initialization_error_is_safe_and_nonzero(self):
        secret_like_error = "invalid config containing sk-test-do-not-print"
        stderr = StringIO()
        with (
            patch.object(sys, "argv", ["project_workflow_v2", "A test project"]),
            patch.object(
                project_workflow_v2,
                "OpenAI",
                side_effect=ValueError(secret_like_error),
            ),
            redirect_stderr(stderr),
        ):
            exit_code = project_workflow_v2.main()

        self.assertEqual(exit_code, 1)
        self.assertIn("Could not initialize the LLM provider", stderr.getvalue())
        self.assertNotIn("sk-test-do-not-print", stderr.getvalue())

    def test_cli_adapter_initialization_error_is_safe_and_nonzero(self):
        secret_like_error = "adapter config containing sk-test-do-not-print"
        stderr = StringIO()
        with (
            patch.object(sys, "argv", ["project_workflow_v2", "A test project"]),
            patch.object(project_workflow_v2, "OpenAI", return_value=object()),
            patch.object(
                project_workflow_v2,
                "OpenAICompatibleProvider",
                side_effect=RuntimeError(secret_like_error),
            ),
            redirect_stderr(stderr),
        ):
            exit_code = project_workflow_v2.main()

        self.assertEqual(exit_code, 1)
        self.assertIn("Could not initialize the LLM provider", stderr.getvalue())
        self.assertNotIn("sk-test-do-not-print", stderr.getvalue())

    def test_cli_preserves_completed_review_and_failed_exit_codes(self):
        for status, expected_exit_code in (
            ("completed", 0),
            ("needs_review", 2),
            ("failed", 1),
        ):
            with self.subTest(status=status):
                report = SimpleNamespace(
                    status=SimpleNamespace(value=status),
                    model_dump=lambda mode: {"status": status},
                )
                with (
                    patch.object(
                        sys,
                        "argv",
                        ["project_workflow_v2", "A test project"],
                    ),
                    patch.object(project_workflow_v2, "OpenAI", return_value=object()),
                    patch.object(
                        project_workflow_v2,
                        "OpenAICompatibleProvider",
                        return_value=object(),
                    ),
                    patch.object(project_workflow_v2, "run_workflow", return_value=report),
                    redirect_stdout(StringIO()),
                    redirect_stderr(StringIO()),
                ):
                    exit_code = project_workflow_v2.main()
                self.assertEqual(exit_code, expected_exit_code)

    def test_empty_project_description_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "non-empty"):
            run_workflow(RecordingProvider(), "   ")


if __name__ == "__main__":
    unittest.main()
