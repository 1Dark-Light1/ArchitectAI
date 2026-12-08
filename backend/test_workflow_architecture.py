import copy
import os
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
from .workflow_context import TokenBudgetConfig
from .workflow_engine import (
    MAX_OUTPUT_TOKEN_RETRIES,
    MAX_STRUCTURED_RESPONSE_RETRIES,
    LLMProvider,
    ProviderCompletion,
    run_workflow,
)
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
        response_sequences: dict[tuple[StageId, str], list[str]] | None = None,
    ):
        self.prompts: list[str] = []
        self.review_overrides = review_overrides or {}
        self.output_overrides = output_overrides or {}
        self.analysis_overrides = analysis_overrides or {}
        self.fail_at = fail_at
        self.response_sequences = {
            key: list(responses)
            for key, responses in (response_sequences or {}).items()
        }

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
        sequence = self.response_sequences.get((stage_id, substage), [])
        if sequence:
            return sequence.pop(0)
        return json.dumps(payload)


def review_response(stage_id: StageId, findings: list[dict[str, str]]) -> str:
    payload = copy.deepcopy(OUTPUT_PAYLOADS["PreliminaryReview"])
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
    payload["findings"] = findings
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

    def test_unresolved_warning_is_preserved_without_pausing_workflow(self):
        provider = RecordingProvider(
            review_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "unresolved_warnings": ["Confirm the user roles."]
                }
            }
        )
        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(report.validation_outcome, ValidationOutcome.PASSED)
        self.assertEqual(len(provider.prompts), 21)
        self.assertEqual(
            report.completed_stages[0].warnings,
            ["Confirm the user roles."],
        )
        self.assertIsNone(report.interrupted_stage)
        self.assertTrue(
            any("STAGE_ID: technology_selection" in prompt for prompt in provider.prompts)
        )

    def test_non_blocking_finding_is_preserved_and_allows_next_stage(self):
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

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(
            [result.stage_id for result in report.completed_stages],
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
        self.assertEqual(
            report.completed_stages[3].validation.findings[0].description,
            "Confirm the relationship cardinality.",
        )
        self.assertEqual(len(provider.prompts), 21)
        self.assertIsNone(report.interrupted_stage)
        self.assertTrue(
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

    def test_non_blocking_finding_is_preserved_without_stopping_workflow(self):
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

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(report.validation_outcome, ValidationOutcome.PASSED)
        self.assertEqual(
            report.completed_stages[0].validation.findings[0].description,
            "A detail needs human confirmation.",
        )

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

    def test_controller_overrides_model_generated_dependency_ids(self):
        provider = RecordingProvider(
            analysis_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "relevant_previous_stage_ids": [
                        StageId.DEVELOPMENT_PLAN.value
                    ]
                },
                StageId.TECHNOLOGY_SELECTION: {
                    "relevant_previous_stage_ids": [
                        StageId.DEVELOPMENT_PLAN.value
                    ]
                },
            }
        )

        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(
            report.completed_stages[0].analysis.relevant_previous_stage_ids,
            [],
        )
        self.assertEqual(
            report.completed_stages[1].analysis.relevant_previous_stage_ids,
            [StageId.PROJECT_ANALYSIS],
        )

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
        self.assertNotIn("assumptions", project_analysis["generated_result"])
        self.assertNotIn("validation_checks", project_analysis)
        caveats = json_section(
            technology_analysis_prompt,
            "RELEVANT_CAVEATS_JSON:\n",
        )
        caveat_texts = [caveat["description"] for caveat in caveats]
        self.assertIn("assumption-context-marker", caveat_texts)
        self.assertIn("constraint-context-marker", caveat_texts)
        self.assertTrue(
            any(
                caveat["kind"] == "finding"
                and caveat["severity"] == "informational"
                and "rate limits" in caveat["description"]
                for caveat in caveats
            )
        )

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

    def test_validation_warnings_are_preserved_in_completed_report(self):
        warning = "Review the uncertain deployment target."
        report = run_workflow(
            RecordingProvider(
                review_overrides={
                    StageId.PROJECT_ANALYSIS: {"unresolved_warnings": [warning]}
                }
            ),
            "Build an event planning web application.",
        )

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(
            report.completed_stages[0].validation.unresolved_warnings,
            [warning],
        )
        self.assertEqual(report.completed_stages[0].warnings, [warning])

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
            "RELEVANT_CAVEATS_JSON:\n",
        )
        self.assertTrue(
            any(
                caveat["kind"] == "warning"
                and caveat["description"] == warning
                and caveat["status"] == "active"
                for caveat in context
            )
        )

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
        for severity in (
            FindingSeverity.NON_BLOCKING,
            FindingSeverity.BLOCKING,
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
                if severity is FindingSeverity.NON_BLOCKING:
                    self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
                    self.assertEqual(
                        report.completed_stages[0].status,
                        WorkflowStatus.COMPLETED,
                    )
                else:
                    self.assertEqual(report.status, WorkflowRunStatus.FAILED)
                    self.assertEqual(
                        report.interrupted_stage.status,
                        WorkflowStatus.FAILED,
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

    def test_enum_guidance_matches_all_llm_output_schemas(self):
        provider = RecordingProvider()
        report = run_workflow(provider, "Build an event planning web application.")
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)

        analysis_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: project_analysis" in prompt
            and "SUBSTAGE: analysis" in prompt
        )
        self.assertIn("relevant_previous_stage_ids[]", analysis_prompt)
        for stage in STAGES:
            self.assertIn(f"`{stage.id.value}`", analysis_prompt)

        api_generation_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: api_design" in prompt
            and "SUBSTAGE: generation" in prompt
        )
        self.assertIn("endpoints[].method", api_generation_prompt)
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"):
            self.assertIn(f"`{method}`", api_generation_prompt)

        security_generation_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: security_analysis" in prompt
            and "SUBSTAGE: generation" in prompt
        )
        self.assertIn("risks[].classification", security_generation_prompt)
        self.assertIn("risks[].severity", security_generation_prompt)
        for value in (
            "confirmed",
            "potential",
            "recommendation",
            "critical",
            "high",
            "medium",
            "low",
            "informational",
        ):
            self.assertIn(f"`{value}`", security_generation_prompt)

    def test_provider_errors_are_not_retried(self):
        provider = RecordingProvider(
            fail_at=(StageId.PROJECT_ANALYSIS, "analysis")
        )

        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(len(provider.prompts), 1)
        self.assertEqual(report.failed_stage.attempts, [])

    def test_valid_finding_category_is_accepted_without_retry(self):
        response = review_response(
            StageId.TECHNOLOGY_SELECTION,
            [
                {
                    "category": "requirement_mismatch",
                    "severity": "informational",
                    "description": "A requirement may need clarification.",
                }
            ],
        )
        provider = RecordingProvider(
            response_sequences={
                (StageId.TECHNOLOGY_SELECTION, "validation"): [response]
            }
        )

        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(len(provider.prompts), 21)
        technology_result = report.completed_stages[1]
        self.assertEqual(
            technology_result.validation.findings[0].category,
            FindingCategory.REQUIREMENT_MISMATCH,
        )
        self.assertEqual(
            technology_result.execution_metadata.substages[2].attempts,
            [],
        )
        validation_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: technology_selection" in prompt
            and "SUBSTAGE: validation" in prompt
        )
        self.assertIn("findings[].category", validation_prompt)
        self.assertIn("`requirement_mismatch`", validation_prompt)
        self.assertIn("checks[].area", validation_prompt)
        self.assertIn('"area":"requirements"', validation_prompt)

    def test_invalid_finding_category_retries_only_validation_substage(self):
        invalid_response = review_response(
            StageId.TECHNOLOGY_SELECTION,
            [
                {
                    "category": "requirements",
                    "severity": "non_blocking",
                    "description": "Confirm the relevant requirement.",
                }
            ],
        )
        valid_response = review_response(
            StageId.TECHNOLOGY_SELECTION,
            [
                {
                    "category": "requirement_mismatch",
                    "severity": "informational",
                    "description": "Confirm the relevant requirement.",
                }
            ],
        )
        provider = RecordingProvider(
            response_sequences={
                (StageId.TECHNOLOGY_SELECTION, "validation"): [
                    invalid_response,
                    valid_response,
                ]
            }
        )

        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(len(provider.prompts), 22)
        technology_result = report.completed_stages[1]
        attempts = technology_result.execution_metadata.substages[2].attempts
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0].attempt_number, 1)
        self.assertEqual(attempts[0].response, invalid_response)
        self.assertIn("requirements", attempts[0].validation_error)
        self.assertIn("requirement_mismatch", attempts[0].validation_error)
        self.assertEqual(attempts[1].attempt_number, 2)
        self.assertEqual(attempts[1].response, valid_response)
        self.assertIsNone(attempts[1].validation_error)

        technology_validation_prompts = [
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: technology_selection" in prompt
            and "SUBSTAGE: validation" in prompt
        ]
        self.assertEqual(len(technology_validation_prompts), 2)
        self.assertIn(
            "RETRY_VALIDATION_ERRORS",
            technology_validation_prompts[1],
        )
        self.assertIn("requirements", technology_validation_prompts[1])
        self.assertIn("`requirement_mismatch`", technology_validation_prompts[1])

        for stage in STAGES:
            with self.subTest(stage=stage.id):
                expected_calls = 4 if stage.id is StageId.TECHNOLOGY_SELECTION else 3
                stage_prompts = [
                    prompt
                    for prompt in provider.prompts
                    if prompt.split("STAGE_ID: ", 1)[1].splitlines()[0]
                    == stage.id.value
                ]
                self.assertEqual(len(stage_prompts), expected_calls)

    def test_invalid_category_on_every_attempt_preserves_error_and_partial_results(self):
        invalid_response = review_response(
            StageId.TECHNOLOGY_SELECTION,
            [
                {
                    "category": "requirements",
                    "severity": "non_blocking",
                    "description": "Confirm the relevant requirement.",
                }
            ],
        )
        provider = RecordingProvider(
            response_sequences={
                (StageId.TECHNOLOGY_SELECTION, "validation"): [
                    invalid_response
                ]
                * (MAX_STRUCTURED_RESPONSE_RETRIES + 1)
            }
        )

        report = run_workflow(provider, "Build an event planning web application.")

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(
            [stage.stage_id for stage in report.completed_stages],
            [StageId.PROJECT_ANALYSIS],
        )
        self.assertEqual(
            report.failed_stage.stage_id,
            StageId.TECHNOLOGY_SELECTION,
        )
        self.assertEqual(report.failed_stage.substage, "validation")
        self.assertIn("failed after 3 attempts", report.failed_stage.description)
        self.assertIn("requirements", report.failed_stage.description)
        self.assertEqual(
            len(report.failed_stage.attempts),
            MAX_STRUCTURED_RESPONSE_RETRIES + 1,
        )
        self.assertEqual(
            report.failed_stage.attempts[0].response,
            invalid_response,
        )
        self.assertIn(
            "requirement_mismatch",
            report.failed_stage.attempts[0].validation_error,
        )
        self.assertIsNotNone(report.partial_analysis)
        self.assertIsNotNone(report.partial_generated_result)
        self.assertEqual(len(provider.prompts), 3 + 2 + MAX_STRUCTURED_RESPONSE_RETRIES + 1)
        self.assertFalse(
            any("STAGE_ID: architecture_design" in prompt for prompt in provider.prompts)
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
            responses = SimpleNamespace(
                create=lambda **kwargs: SimpleNamespace(
                    status="completed",
                    output_text="",
                    usage=None,
                    model="mock-model",
                    incomplete_details=None,
                )
            )

        provider = OpenAICompatibleProvider(EmptyResponseClient(), "mock-model")
        with self.assertRaisesRegex(RuntimeError, "empty response"):
            provider.complete("system", "user", max_tokens=10)

        report = run_workflow(
            provider,
            "Build an event planning web application.",
            token_budget=TokenBudgetConfig(),
        )
        self.assertEqual(report.failed_stage.stage_id, StageId.PROJECT_ANALYSIS)
        self.assertEqual(report.failed_stage.substage, "analysis")
        self.assertIn("empty", report.failed_stage.description)
        self.assertNotIn("takes 3 positional", report.failed_stage.description)
        self.assertIsNone(report.validation_outcome)
        self.assertEqual(report.token_usage.requests_sent, MAX_STRUCTURED_RESPONSE_RETRIES + 1)
        self.assertEqual(report.token_usage.successful_requests, MAX_STRUCTURED_RESPONSE_RETRIES + 1)
        self.assertEqual(report.token_usage.usage_reports, 0)

    def test_openai_responses_usage_metadata_is_extracted(self):
        response = SimpleNamespace(
            status="completed",
            output_text='{"summary":"ok"}',
            usage=SimpleNamespace(
                input_tokens=41,
                output_tokens=7,
                total_tokens=48,
            ),
            model="gpt-6-luna",
        )
        client = SimpleNamespace(
            responses=SimpleNamespace(create=lambda **kwargs: response)
        )
        provider = OpenAICompatibleProvider(client, "configured-model")

        with self.assertLogs("backend.project_workflow_v2", level="INFO") as captured:
            completion = provider.complete_with_usage(
                "system prompt",
                "private project description",
                max_tokens=50,
                stage_id="project_analysis",
                substage="analysis",
                attempt_number=1,
                estimated_input_tokens=45,
                token_count_method="test-estimate",
            )

        self.assertEqual(completion.content, '{"summary":"ok"}')
        self.assertEqual(completion.model_identifier, "gpt-6-luna")
        self.assertEqual(completion.actual_input_tokens, 41)
        self.assertEqual(completion.actual_output_tokens, 7)
        self.assertEqual(completion.actual_total_tokens, 48)
        self.assertIsNotNone(completion.request_duration_seconds)
        self.assertNotIn(
            "private project description",
            "\n".join(captured.output),
        )
        self.assertNotIn("system prompt", "\n".join(captured.output))

    def test_openai_responses_incomplete_usage_metadata_is_extracted(self):
        response = SimpleNamespace(
            status="incomplete",
            output_text='{"technologies":[{"category":"frontend"',
            usage=SimpleNamespace(
                input_tokens=57,
                output_tokens=3200,
                total_tokens=3257,
            ),
            model="gpt-6-luna",
            incomplete_details=SimpleNamespace(reason="max_output_tokens"),
        )
        client = SimpleNamespace(
            responses=SimpleNamespace(create=lambda **kwargs: response)
        )
        provider = OpenAICompatibleProvider(client, "configured-model")

        with self.assertLogs("backend.project_workflow_v2", level="INFO") as captured:
            completion = provider.complete_with_usage(
                "system prompt",
                "user prompt",
                max_tokens=3200,
                stage_id="technology_selection",
                substage="generation",
                attempt_number=1,
                estimated_input_tokens=45,
                token_count_method="test-estimate",
            )

        self.assertEqual(completion.response_status, "incomplete")
        self.assertEqual(completion.incomplete_reason, "max_output_tokens")
        self.assertTrue(completion.content.startswith('{"technologies"'))
        self.assertEqual(completion.actual_input_tokens, 57)
        self.assertEqual(completion.actual_output_tokens, 3200)
        self.assertEqual(completion.actual_total_tokens, 3257)
        self.assertIn("response_status=incomplete", "\n".join(captured.output))
        self.assertIn("incomplete_reason=max_output_tokens", "\n".join(captured.output))

    def test_openai_responses_cached_input_usage_is_extracted(self):
        response = SimpleNamespace(
            status="completed",
            output_text='{"summary":"ok"}',
            usage={
                "input_tokens": 41,
                "output_tokens": 7,
                "total_tokens": 48,
                "input_tokens_details": {"cached_tokens": 12},
            },
            model="gpt-6-luna",
        )
        client = SimpleNamespace(
            responses=SimpleNamespace(create=lambda **kwargs: response)
        )
        provider = OpenAICompatibleProvider(client, "configured-model")

        completion = provider.complete_with_usage(
            "system",
            "user",
            max_tokens=50,
            stage_id="project_analysis",
            substage="analysis",
            attempt_number=1,
            estimated_input_tokens=45,
            token_count_method="test-estimate",
        )

        self.assertEqual(completion.actual_input_tokens, 41)
        self.assertEqual(completion.actual_cached_input_tokens, 12)
        self.assertEqual(completion.actual_output_tokens, 7)

    def test_openai_responses_missing_usage_is_safe(self):
        response = SimpleNamespace(
            status="completed",
            output_text='{"summary":"ok"}',
            usage=None,
            model="configured-model",
        )
        client = SimpleNamespace(
            responses=SimpleNamespace(create=lambda **kwargs: response)
        )
        provider = OpenAICompatibleProvider(client, "configured-model")

        completion = provider.complete_with_usage(
            "system",
            "user",
            max_tokens=50,
            stage_id="project_analysis",
            substage="analysis",
            attempt_number=1,
            estimated_input_tokens=45,
            token_count_method="test-estimate",
        )

        self.assertIsNone(completion.actual_input_tokens)
        self.assertIsNone(completion.actual_output_tokens)
        self.assertIsNone(completion.actual_total_tokens)

    def test_openai_incomplete_response_without_usage_keeps_status_and_reason(self):
        response = SimpleNamespace(
            status="incomplete",
            output_text='{"technologies":[',
            usage=None,
            model="configured-model",
            incomplete_details=SimpleNamespace(reason="max_output_tokens"),
        )
        client = SimpleNamespace(
            responses=SimpleNamespace(create=lambda **kwargs: response)
        )
        provider = OpenAICompatibleProvider(client, "configured-model")

        completion = provider.complete_with_usage(
            "system",
            "user",
            max_tokens=3200,
            stage_id="technology_selection",
            substage="generation",
            attempt_number=1,
            estimated_input_tokens=45,
            token_count_method="test-estimate",
        )

        self.assertEqual(completion.response_status, "incomplete")
        self.assertEqual(completion.incomplete_reason, "max_output_tokens")
        self.assertIsNone(completion.actual_input_tokens)
        self.assertIsNone(completion.actual_output_tokens)
        self.assertIsNone(completion.actual_total_tokens)

    def test_max_output_tokens_retry_is_bounded_and_partial_json_is_not_accepted(self):
        partial_response = '{"technologies":[{"category":"frontend"'

        class AlwaysIncompleteTechnologyProvider(RecordingProvider):
            def __init__(self, *, always_incomplete=True):
                super().__init__()
                self.technology_output_limits = []
                self.always_incomplete = always_incomplete

            def complete_with_usage(
                self,
                system_prompt: str,
                user_prompt: str,
                *,
                max_tokens: int,
                stage_id: str,
                substage: str,
                attempt_number: int,
                estimated_input_tokens: int,
                token_count_method: str,
            ) -> ProviderCompletion:
                if (
                    stage_id == StageId.TECHNOLOGY_SELECTION.value
                    and substage == "generation"
                ):
                    self.technology_output_limits.append(max_tokens)
                    if (
                        self.always_incomplete
                        or len(self.technology_output_limits) == 1
                    ):
                        self.prompts.append(user_prompt)
                        return ProviderCompletion(
                            content=partial_response,
                            model_identifier="mock-model",
                            actual_input_tokens=57,
                            actual_output_tokens=max_tokens,
                            actual_total_tokens=57 + max_tokens,
                            response_status="incomplete",
                            incomplete_reason="max_output_tokens",
                        )

                content = self.complete(
                    system_prompt,
                    user_prompt,
                    max_tokens=max_tokens,
                )
                return ProviderCompletion(
                    content=content,
                    model_identifier="mock-model",
                    actual_input_tokens=57,
                    actual_output_tokens=17,
                    actual_total_tokens=74,
                )

        provider = AlwaysIncompleteTechnologyProvider()
        report = run_workflow(
            provider,
            "Build an event planning web application.",
            token_budget=TokenBudgetConfig(
                context_window_tokens=100_000,
                safety_margin_tokens=500,
            ),
        )

        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(len(report.completed_stages), 1)
        self.assertEqual(
            report.failed_stage.stage_id,
            StageId.TECHNOLOGY_SELECTION,
        )
        self.assertEqual(report.failed_stage.substage, "generation")
        self.assertIn("max_output_tokens", report.failed_stage.description)
        self.assertEqual(
            provider.technology_output_limits,
            [3200, 6400, 12800, 25600],
        )
        self.assertEqual(
            len(provider.technology_output_limits),
            MAX_OUTPUT_TOKEN_RETRIES + 1,
        )
        self.assertEqual(
            [attempt.response for attempt in report.failed_stage.attempts],
            [partial_response] * 4,
        )
        self.assertEqual(
            [attempt.validation_error for attempt in report.failed_stage.attempts],
            [
                "Model response status was 'incomplete' "
                "(reason: max_output_tokens)"
            ]
            * 4,
        )

        generation_records = [
            record
            for record in report.token_usage.requests
            if record.stage_id is StageId.TECHNOLOGY_SELECTION
            and record.substage == "generation"
        ]
        self.assertEqual(
            [record.request_status for record in generation_records],
            ["incomplete"] * 4,
        )
        self.assertEqual(
            [record.response_status for record in generation_records],
            ["incomplete"] * 4,
        )
        self.assertEqual(
            [record.incomplete_reason for record in generation_records],
            ["max_output_tokens"] * 4,
        )
        self.assertEqual(
            [record.actual_output_tokens for record in generation_records],
            [3200, 6400, 12800, 25600],
        )
        self.assertEqual(
            [record.effective_input_limit for record in generation_records],
            [12_000] * 4,
        )
        self.assertEqual(report.token_usage.incomplete_requests, 4)
        self.assertEqual(report.token_usage.failed_requests, 0)

        recovering_provider = AlwaysIncompleteTechnologyProvider(
            always_incomplete=False
        )
        recovered_report = run_workflow(
            recovering_provider,
            "Build an event planning web application.",
            token_budget=TokenBudgetConfig(),
        )
        self.assertEqual(recovered_report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(
            recovering_provider.technology_output_limits,
            [3200, 6400],
        )
        technology_stage = next(
            stage
            for stage in recovered_report.completed_stages
            if stage.stage_id is StageId.TECHNOLOGY_SELECTION
        )
        self.assertEqual(
            technology_stage.execution_metadata.substages[1].attempts[0].response,
            partial_response,
        )
        recovered_records = [
            record
            for record in recovered_report.token_usage.requests
            if record.stage_id is StageId.TECHNOLOGY_SELECTION
            and record.substage == "generation"
        ]
        self.assertEqual(
            [record.request_status for record in recovered_records],
            ["incomplete", "succeeded"],
        )
        self.assertEqual(
            [record.actual_output_tokens for record in recovered_records],
            [3200, 17],
        )

    def test_output_budget_retry_applies_to_analysis_substages_too(self):
        class IncompleteAnalysisProvider(RecordingProvider):
            def __init__(self):
                super().__init__()
                self.output_limits = []

            def complete_with_usage(
                self,
                system_prompt,
                user_prompt,
                *,
                max_tokens,
                stage_id,
                substage,
                attempt_number,
                estimated_input_tokens,
                token_count_method,
            ):
                if stage_id == StageId.PROJECT_ANALYSIS.value and substage == "analysis":
                    self.output_limits.append(max_tokens)
                    if len(self.output_limits) == 1:
                        return ProviderCompletion(
                            content='{"summary":"partial"',
                            model_identifier="mock-model",
                            actual_input_tokens=100,
                            actual_output_tokens=max_tokens,
                            response_status="incomplete",
                            incomplete_reason="max_output_tokens",
                        )
                content = self.complete(
                    system_prompt,
                    user_prompt,
                    max_tokens=max_tokens,
                )
                return ProviderCompletion(
                    content=content,
                    model_identifier="mock-model",
                    actual_input_tokens=100,
                    actual_output_tokens=20,
                )

        provider = IncompleteAnalysisProvider()
        report = run_workflow(
            provider,
            "Build an event planning web application.",
            token_budget=TokenBudgetConfig(context_window_tokens=50_000),
        )
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(provider.output_limits, [900, 1800])

    def test_cli_client_initialization_error_is_safe_and_nonzero(self):
        secret_like_error = "invalid config containing sk-test-do-not-print"
        stderr = StringIO()
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}),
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
            patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}),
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
                    patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}),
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
