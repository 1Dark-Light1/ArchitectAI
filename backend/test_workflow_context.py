import unittest
from types import SimpleNamespace
from unittest.mock import patch

from .test_workflow_architecture import RecordingProvider, json_section
from .workflow_context import (
    CHAT_MESSAGE_OVERHEAD_TOKENS,
    CONTEXT_PROFILES,
    CaveatLedger,
    InputTokenCount,
    PromptBudgetExceeded,
    RequirementType,
    SourceRequirementLedger,
    SubstageName,
    TokenBudgetConfig,
    TiktokenTokenCounter,
    Utf8ByteTokenCounter,
    build_stage_context,
    enforce_prompt_budget,
    reduce_stage_context,
    resolve_token_counter,
    validate_reduced_context,
)
from .workflow_definitions import STAGES
from .project_workflow_v2 import OpenAICompatibleProvider
from .workflow_capabilities import (
    CAPABILITY_CACHE,
    discover_model_capabilities,
)
from .workflow_engine import (
    SYSTEM_PROMPT,
    ProviderCompletion,
    WorkflowUsageCollector,
    _build_substage_prompt,
    run_workflow,
)
from .workflow_pricing import estimate_request_cost_usd
from .workflow_models import (
    FindingCategory,
    FindingSeverity,
    StageAnalysis,
    StageId,
    ValidationFinding,
    WorkflowRunStatus,
)


PROJECT_DESCRIPTION = (
    "Users must be able to export reports.\n"
    "The service must protect stored data."
)


class FixedTokenCounter:
    def __init__(self, count: int):
        self.count = count

    def count_input_tokens(self, system_prompt: str, user_prompt: str):
        return InputTokenCount(self.count, "fixed-test-counter")


class MarkerTokenCounter:
    def count_input_tokens(self, system_prompt: str, user_prompt: str):
        count = 9000 if '"source_excerpt":' in user_prompt else 1
        return InputTokenCount(count, "marker-test-counter")


class RetryLimitTokenCounter:
    def count_input_tokens(self, system_prompt: str, user_prompt: str):
        count = 3000 if "RETRY_VALIDATION_ERRORS:" in user_prompt else 100
        return InputTokenCount(count, "retry-limit-test-counter")


class UsageRecordingProvider(RecordingProvider):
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
        response = self.complete(
            system_prompt,
            user_prompt,
            max_tokens=max_tokens,
        )
        return ProviderCompletion(
            content=response,
            model_identifier="mock-model",
            actual_input_tokens=estimated_input_tokens - 1,
            actual_output_tokens=17,
            actual_total_tokens=estimated_input_tokens + 16,
            request_duration_seconds=0.01,
        )


class WorkflowContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        provider = RecordingProvider(
            analysis_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "assumptions": ["Users have authenticated accounts."],
                    "constraints": ["Stored data must be encrypted."],
                }
            },
            output_overrides={
                (StageId.PROJECT_ANALYSIS, "generation"): {
                    "functional_requirements": [
                        {
                            "description": "Users must be able to export reports.",
                            "priority": "high",
                        }
                    ],
                    "non_functional_requirements": [
                        {
                            "description": "The service must protect stored data.",
                            "priority": "high",
                        }
                    ],
                    "assumptions": ["Users have authenticated accounts."],
                }
            },
            review_overrides={
                StageId.PROJECT_ANALYSIS: {
                    "warnings": ["Confirm the retention period."],
                    "findings": [
                        {
                            "category": "security",
                            "severity": "informational",
                            "description": "Review data access boundaries.",
                        }
                    ],
                }
            },
        )
        cls.provider = provider
        cls.report = run_workflow(provider, PROJECT_DESCRIPTION)
        if cls.report.status is not WorkflowRunStatus.COMPLETED:
            raise AssertionError("Synthetic context workflow did not complete.")
        cls.results = {
            result.stage_id: result for result in cls.report.completed_stages
        }
        source_ledger = SourceRequirementLedger.from_description(PROJECT_DESCRIPTION)
        cls.source_ledger = source_ledger.with_project_analysis(
            cls.results[StageId.PROJECT_ANALYSIS].generated_result
        )
        caveat_ledger = CaveatLedger()
        for result in cls.report.completed_stages:
            caveat_ledger = caveat_ledger.with_stage_result(
                result,
                cls.source_ledger,
            )
        cls.caveat_ledger = caveat_ledger

    def build_context(self, stage_id: StageId, substage_name: SubstageName):
        stage = next(stage for stage in STAGES if stage.id is stage_id)
        analysis = StageAnalysis(
            summary="Synthetic current analysis.",
            relevant_previous_stage_ids=[StageId.DEVELOPMENT_PLAN],
        )
        generated = self.results[stage_id].generated_result
        return build_stage_context(
            stage,
            substage_name,
            self.source_ledger,
            self.results,
            current_analysis=(
                analysis
                if substage_name
                in (SubstageName.GENERATION, SubstageName.VALIDATION)
                else None
            ),
            current_generated_result=(
                generated if substage_name is SubstageName.VALIDATION else None
            ),
            caveat_ledger=self.caveat_ledger,
        )

    def test_exactly_21_profiles_exist(self):
        expected = {
            (stage.id, SubstageName(substage.name))
            for stage in STAGES
            for substage in stage.substages
        }
        self.assertEqual(len(CONTEXT_PROFILES), 21)
        self.assertEqual(set(CONTEXT_PROFILES), expected)

    def test_each_profile_includes_only_its_declared_dependencies(self):
        for stage in STAGES:
            for substage in stage.substages:
                with self.subTest(stage=stage.id, substage=substage.name):
                    context = self.build_context(
                        stage.id,
                        SubstageName(substage.name),
                    )
                    expected = {dependency.value for dependency in stage.dependencies}
                    self.assertEqual(
                        set(context["previous_stage_results"]),
                        expected,
                    )
                    self.assertEqual(
                        context["controller_dependencies"],
                        [dependency.value for dependency in stage.dependencies],
                    )

    def test_profiles_exclude_future_and_unrelated_stages(self):
        context = self.build_context(
            StageId.TECHNOLOGY_SELECTION,
            SubstageName.ANALYSIS,
        )
        self.assertEqual(
            list(context["previous_stage_results"]),
            [StageId.PROJECT_ANALYSIS.value],
        )
        self.assertNotIn(
            StageId.ARCHITECTURE_DESIGN.value,
            context["previous_stage_results"],
        )

    def test_generation_receives_the_complete_current_analysis(self):
        context = self.build_context(
            StageId.ARCHITECTURE_DESIGN,
            SubstageName.GENERATION,
        )
        self.assertEqual(
            context["current_stage_analysis"]["summary"],
            "Synthetic current analysis.",
        )
        self.assertEqual(
            context["current_stage_analysis"]["relevant_previous_stage_ids"],
            [
                StageId.PROJECT_ANALYSIS.value,
                StageId.TECHNOLOGY_SELECTION.value,
            ],
        )

    def test_validation_receives_analysis_and_complete_generation_output(self):
        context = self.build_context(
            StageId.ARCHITECTURE_DESIGN,
            SubstageName.VALIDATION,
        )
        expected = self.results[
            StageId.ARCHITECTURE_DESIGN
        ].generated_result.model_dump(mode="json")
        self.assertEqual(
            context["current_stage_generated_result"],
            expected,
        )
        self.assertIn("components", context["current_stage_generated_result"])
        self.assertIn("connections", context["current_stage_generated_result"])

    def test_requirement_ids_and_source_references_survive_context_building(self):
        requirements = self.source_ledger.requirements
        self.assertEqual(len(requirements), 2)
        functional = next(
            requirement
            for requirement in requirements
            if requirement.requirement_type is RequirementType.FUNCTIONAL
        )
        self.assertTrue(functional.id.startswith("req-functional-"))
        self.assertEqual(
            functional.description,
            "Users must be able to export reports.",
        )
        self.assertEqual(
            functional.source_excerpt,
            "Users must be able to export reports.",
        )
        self.assertEqual(functional.source_reference, "project_description#line=1")

        rebuilt = SourceRequirementLedger.from_description(
            PROJECT_DESCRIPTION
        ).with_project_analysis(
            self.results[StageId.PROJECT_ANALYSIS].generated_result
        )
        self.assertEqual(
            [requirement.id for requirement in rebuilt.requirements],
            [requirement.id for requirement in requirements],
        )
        context = self.build_context(
            StageId.TECHNOLOGY_SELECTION,
            SubstageName.ANALYSIS,
        )
        self.assertEqual(
            [item["id"] for item in context["source_requirements"]],
            [requirement.id for requirement in requirements],
        )

    def test_all_21_substages_have_stage_specific_input_and_output_limits(self):
        expected_budgets = {
            StageId.PROJECT_ANALYSIS: (
                (8_000, 10_000, 10_000),
                (900, 1_800, 1_500),
            ),
            StageId.TECHNOLOGY_SELECTION: (
                (10_000, 12_000, 14_000),
                (1_000, 3_200, 1_800),
            ),
            StageId.ARCHITECTURE_DESIGN: (
                (12_000, 14_000, 16_000),
                (1_100, 2_000, 2_000),
            ),
            StageId.DATABASE_DESIGN: (
                (14_000, 16_000, 18_000),
                (1_200, 2_200, 2_200),
            ),
            StageId.API_DESIGN: (
                (14_000, 16_000, 20_000),
                (1_200, 2_400, 2_400),
            ),
            StageId.SECURITY_ANALYSIS: (
                (16_000, 18_000, 22_000),
                (1_300, 2_200, 2_600),
            ),
            StageId.DEVELOPMENT_PLAN: (
                (20_000, 22_000, 26_000),
                (1_500, 2_600, 2_800),
            ),
        }
        all_substages = []
        for stage in STAGES:
            with self.subTest(stage=stage.id):
                input_limits = tuple(
                    substage.max_input_tokens for substage in stage.substages
                )
                output_limits = tuple(
                    substage.max_tokens for substage in stage.substages
                )
                expected_inputs, expected_outputs = expected_budgets[stage.id]
                self.assertEqual(input_limits, expected_inputs)
                self.assertEqual(output_limits, expected_outputs)
                self.assertTrue(all(value > 0 for value in input_limits))
                self.assertTrue(all(value > 0 for value in output_limits))
                all_substages.extend(stage.substages)

        self.assertEqual(len(all_substages), 21)
        self.assertEqual(len({id(substage) for substage in all_substages}), 21)

    def test_effective_input_budget_uses_stage_limit_and_global_reservations(self):
        stage = next(
            stage for stage in STAGES if stage.id is StageId.ARCHITECTURE_DESIGN
        )
        analysis, generation, validation = stage.substages
        large_window = TokenBudgetConfig(
            context_window_tokens=1_050_000,
            safety_margin_tokens=8_192,
        )
        self.assertEqual(large_window.effective_input_tokens(analysis), 12_000)
        self.assertEqual(large_window.effective_input_tokens(generation), 14_000)
        self.assertEqual(large_window.effective_input_tokens(validation), 16_000)

        constrained_window = TokenBudgetConfig(
            context_window_tokens=3_000,
            safety_margin_tokens=100,
        )
        self.assertEqual(constrained_window.effective_input_tokens(generation), 900)
        self.assertEqual(constrained_window.effective_input_tokens(validation), 900)

    def test_invalid_budget_configuration_rejects_output_over_reservation(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            TokenBudgetConfig(context_window_tokens=0)
        with self.assertRaisesRegex(ValueError, "non-negative"):
            TokenBudgetConfig(safety_margin_tokens=-1)

        stage = next(
            stage for stage in STAGES if stage.id is StageId.PROJECT_ANALYSIS
        )
        budget = TokenBudgetConfig(
            context_window_tokens=1000,
            safety_margin_tokens=200,
        )
        with self.assertRaisesRegex(ValueError, "Reserved output tokens exceed"):
            budget.effective_input_tokens(stage.substages[2])

    def test_substage_limit_is_enforced_with_a_large_global_window(self):
        stage = next(stage for stage in STAGES if stage.id is StageId.API_DESIGN)
        with self.assertRaisesRegex(PromptBudgetExceeded, "effective_input_limit=14000"):
            enforce_prompt_budget(
                "system",
                "prompt",
                stage=stage,
                substage=stage.substages[0],
                budget=TokenBudgetConfig(context_window_tokens=1_050_000),
                token_counter=FixedTokenCounter(14001),
            )

    def test_safe_reductions_preserve_requirements_caveats_and_full_result(self):
        context = self.build_context(
            StageId.PROJECT_ANALYSIS,
            SubstageName.VALIDATION,
        )
        profile = CONTEXT_PROFILES[
            (StageId.PROJECT_ANALYSIS, SubstageName.VALIDATION)
        ]
        original_generated = self.results[
            StageId.PROJECT_ANALYSIS
        ].generated_result.model_dump(mode="json")
        original_context = context
        reductions = []

        for name in profile.safely_omittable_fields:
            reduced = reduce_stage_context(context, profile, name)
            if reduced != context:
                reductions.append(name)
                validate_reduced_context(
                    original_context,
                    reduced,
                    profile,
                    tuple(reductions),
                )
                context = reduced

        self.assertIn("duplicate_requirement_excerpts", reductions)
        self.assertEqual(
            [item["id"] for item in context["source_requirements"]],
            [item.id for item in self.source_ledger.requirements],
        )
        self.assertEqual(context["caveats"], original_context["caveats"])
        self.assertEqual(
            context["current_stage_generated_result"],
            original_generated,
        )
        self.assertEqual(
            self.results[StageId.PROJECT_ANALYSIS]
            .generated_result.model_dump(mode="json"),
            original_generated,
        )
        self.assertEqual(
            context["original_project_description"],
            PROJECT_DESCRIPTION,
        )

    def test_context_validation_rejects_loss_of_caveats(self):
        context = self.build_context(
            StageId.ARCHITECTURE_DESIGN,
            SubstageName.GENERATION,
        )
        profile = CONTEXT_PROFILES[
            (StageId.ARCHITECTURE_DESIGN, SubstageName.GENERATION)
        ]
        reduced = reduce_stage_context(
            context,
            profile,
            "duplicate_controller_dependency_ids",
        )
        reduced["caveats"] = []
        with self.assertRaisesRegex(ValueError, "mandatory information"):
            validate_reduced_context(
                context,
                reduced,
                profile,
                ("duplicate_controller_dependency_ids",),
            )

    def test_security_findings_and_caveat_provenance_survive_reduction(self):
        from .workflow_context import (
            CaveatKind,
            CaveatStatus,
            ContextCaveat,
        )

        security_finding = ContextCaveat(
            id="cav-security-blocking",
            kind=CaveatKind.FINDING,
            description="Confirmed access-control risk requires mitigation.",
            source_stage_id=StageId.ARCHITECTURE_DESIGN,
            source_substage=SubstageName.VALIDATION,
            severity=FindingSeverity.BLOCKING,
            status=CaveatStatus.UNRESOLVED,
            related_requirement_ids=[self.source_ledger.requirements[0].id],
        )
        stage = next(item for item in STAGES if item.id is StageId.API_DESIGN)
        context = build_stage_context(
            stage,
            SubstageName.ANALYSIS,
            self.source_ledger,
            {
                dependency: result
                for dependency, result in self.results.items()
                if dependency in stage.dependencies
            },
            caveat_ledger=CaveatLedger(entries=[security_finding]),
        )
        profile = CONTEXT_PROFILES[(stage.id, SubstageName.ANALYSIS)]
        reduced = reduce_stage_context(
            context,
            profile,
            "empty_optional_collections",
        )
        validate_reduced_context(
            context,
            reduced,
            profile,
            ("empty_optional_collections",),
        )
        preserved = next(
            item for item in reduced["caveats"] if item["id"] == security_finding.id
        )
        self.assertEqual(preserved["severity"], FindingSeverity.BLOCKING.value)
        self.assertEqual(preserved["status"], CaveatStatus.UNRESOLVED.value)
        self.assertEqual(
            preserved["related_requirement_ids"],
            security_finding.related_requirement_ids,
        )
        self.assertEqual(
            preserved["source_stage_id"],
            StageId.ARCHITECTURE_DESIGN.value,
        )

    def test_gpt_6_luna_uses_labeled_o200k_approximation(self):
        try:
            import tiktoken
        except ImportError:
            self.skipTest("tiktoken is not installed")

        with patch.dict("sys.modules", {"transformers": None}):
            counter = resolve_token_counter("gpt-6-luna")
        self.assertIsInstance(counter, TiktokenTokenCounter)
        count = counter.count_input_tokens("Instructions", "User input")
        self.assertEqual(
            count.method,
            "tiktoken-o200k_base-approximation:gpt-6-luna",
        )
        encoding = tiktoken.get_encoding("o200k_base")
        self.assertEqual(
            count.count,
            len(encoding.encode("Instructions"))
            + len(encoding.encode("User input"))
            + CHAT_MESSAGE_OVERHEAD_TOKENS,
        )
        self.assertTrue(count.is_estimate)

    def test_exact_tiktoken_mapping_is_preferred_over_approximation(self):
        try:
            import tiktoken
        except ImportError:
            self.skipTest("tiktoken is not installed")

        with patch.dict("sys.modules", {"transformers": None}):
            counter = resolve_token_counter("gpt-4o")
        self.assertIsInstance(counter, TiktokenTokenCounter)
        count = counter.count_input_tokens("Instructions", "User input")
        self.assertEqual(
            count.method,
            "tiktoken-exact-model-chat-estimate:gpt-4o",
        )

    def test_utf8_estimate_is_last_fallback_when_tiktoken_is_unavailable(self):
        with patch.dict(
            "sys.modules",
            {"transformers": None, "tiktoken": None, "tiktoken.model": None},
        ):
            counter = resolve_token_counter("gpt-6-luna")
        count = counter.count_input_tokens("Instructions", "User input")
        self.assertEqual(count.method, "utf8-byte-based-estimate")
        self.assertTrue(count.is_estimate)

    def test_selected_model_counter_still_enforces_substage_input_limit(self):
        try:
            import tiktoken
        except ImportError:
            self.skipTest("tiktoken is not installed")

        with patch.dict("sys.modules", {"transformers": None}):
            counter = resolve_token_counter("gpt-6-luna")
        stage = next(stage for stage in STAGES if stage.id is StageId.API_DESIGN)
        with self.assertRaisesRegex(
            PromptBudgetExceeded,
            "effective_input_limit=14000",
        ):
            enforce_prompt_budget(
                "Instructions",
                "token " * 20_000,
                stage=stage,
                substage=stage.substages[0],
                budget=TokenBudgetConfig(context_window_tokens=1_050_000),
                token_counter=counter,
            )

    def test_transitive_dependency_caveats_are_preserved(self):
        from .workflow_context import (
            CaveatKind,
            CaveatStatus,
            ContextCaveat,
        )

        technology_finding = ContextCaveat(
            id="cav-tech-warning",
            kind=CaveatKind.FINDING,
            description="Check the selected runtime compatibility.",
            source_stage_id=StageId.TECHNOLOGY_SELECTION,
            source_substage=SubstageName.VALIDATION,
            severity=FindingSeverity.NON_BLOCKING,
            status=CaveatStatus.UNRESOLVED,
        )
        api_stage = next(stage for stage in STAGES if stage.id is StageId.API_DESIGN)
        context = build_stage_context(
            api_stage,
            SubstageName.ANALYSIS,
            self.source_ledger,
            {
                dependency: result
                for dependency, result in self.results.items()
                if dependency in api_stage.dependencies
            },
            caveat_ledger=CaveatLedger(entries=[technology_finding]),
        )
        self.assertEqual(context["caveats"][0]["id"], "cav-tech-warning")

    def test_assumptions_constraints_warnings_and_findings_keep_provenance(self):
        caveats = self.caveat_ledger.entries
        expected = {
            ("assumption", "Users have authenticated accounts.", "analysis"),
            ("constraint", "Stored data must be encrypted.", "analysis"),
            ("warning", "Confirm the retention period.", "validation"),
            ("finding", "Review data access boundaries.", "validation"),
        }
        actual = {
            (
                caveat.kind.value,
                caveat.description,
                caveat.source_substage.value,
            )
            for caveat in caveats
        }
        self.assertTrue(expected.issubset(actual))
        account_assumptions = [
            caveat
            for caveat in caveats
            if caveat.description == "Users have authenticated accounts."
        ]
        self.assertEqual(len(account_assumptions), 1)
        self.assertEqual(
            account_assumptions[0].source_substage,
            SubstageName.ANALYSIS,
        )
        self.assertEqual(
            [
                (source.stage_id, source.substage)
                for source in account_assumptions[0].additional_sources
            ],
            [(StageId.PROJECT_ANALYSIS, SubstageName.GENERATION)],
        )
        finding = next(
            caveat
            for caveat in caveats
            if caveat.description == "Review data access boundaries."
        )
        self.assertEqual(finding.source_stage_id, StageId.PROJECT_ANALYSIS)
        self.assertEqual(finding.severity, FindingSeverity.INFORMATIONAL)
        self.assertEqual(finding.status.value, "informational")

        original = self.results[StageId.PROJECT_ANALYSIS]
        validation = original.validation.model_copy(
            update={
                "unresolved_assumptions": ["Confirm account ownership."],
                "unresolved_warnings": ["Retention policy remains undecided."],
            }
        )
        with_unresolved = original.model_copy(update={"validation": validation})
        ledger = CaveatLedger().with_stage_result(
            with_unresolved,
            self.source_ledger,
        )
        unresolved = {
            entry.description: entry.status.value
            for entry in ledger.entries
        }
        self.assertEqual(unresolved["Confirm account ownership."], "unresolved")
        self.assertEqual(
            unresolved["Retention policy remains undecided."],
            "unresolved",
        )

    def test_related_requirement_ids_are_preserved_on_validation_findings(self):
        requirement_id = self.source_ledger.requirements[0].id
        original = self.results[StageId.PROJECT_ANALYSIS]
        finding = ValidationFinding(
            category=FindingCategory.REQUIREMENT_MISMATCH,
            severity=FindingSeverity.INFORMATIONAL,
            description="Review the report export requirement.",
            related_requirement_ids=[requirement_id],
        )
        validation = original.validation.model_copy(update={"findings": [finding]})
        linked_result = original.model_copy(update={"validation": validation})
        ledger = CaveatLedger().with_stage_result(
            linked_result,
            self.source_ledger,
        )
        linked = next(
            caveat
            for caveat in ledger.entries
            if caveat.description == finding.description
        )
        self.assertEqual(linked.related_requirement_ids, [requirement_id])

    def test_duplicate_requirement_fields_are_not_repeated_in_dependency_output(self):
        context = self.build_context(
            StageId.TECHNOLOGY_SELECTION,
            SubstageName.ANALYSIS,
        )
        project = context["previous_stage_results"]["project_analysis"]
        generated = project["generated_result"]
        self.assertNotIn("functional_requirements", generated)
        self.assertNotIn("non_functional_requirements", generated)
        self.assertEqual(len(context["source_requirements"]), 2)
        self.assertNotIn("assumptions", generated)

    def test_dependency_projection_matches_declared_field_selectors(self):
        context = self.build_context(
            StageId.ARCHITECTURE_DESIGN,
            SubstageName.ANALYSIS,
        )
        profile = CONTEXT_PROFILES[
            (StageId.ARCHITECTURE_DESIGN, SubstageName.ANALYSIS)
        ]
        for dependency_id, selectors in profile.required_previous_fields:
            projected = context["previous_stage_results"][dependency_id.value]
            expected_roots = {
                selector.split(".")[1]
                for selector in selectors
                if selector.startswith("generated_result.")
            }
            if "generated_result" in selectors:
                expected_roots = set(
                    self.results[dependency_id]
                    .generated_result.model_dump(mode="json")
                    .keys()
                )
            self.assertEqual(
                set(projected["generated_result"]),
                expected_roots,
            )

        technology = context["previous_stage_results"][
            StageId.TECHNOLOGY_SELECTION.value
        ]["generated_result"]["technologies"][0]
        self.assertIn("recommended", technology)
        self.assertIn("compatibility_notes", technology)
        self.assertNotIn("alternatives", technology)

    def test_original_description_remains_available_to_validation(self):
        generation = self.build_context(
            StageId.API_DESIGN,
            SubstageName.GENERATION,
        )
        validation = self.build_context(
            StageId.API_DESIGN,
            SubstageName.VALIDATION,
        )
        self.assertNotIn("original_project_description", generation)
        self.assertEqual(
            validation["original_project_description"],
            PROJECT_DESCRIPTION,
        )

    def test_stage_one_validation_prompt_contains_new_source_ids(self):
        validation_prompt = next(
            prompt
            for prompt in self.provider.prompts
            if "STAGE_ID: project_analysis" in prompt
            and "SUBSTAGE: validation" in prompt
        )
        source_items = json_section(
            validation_prompt,
            "SOURCE_REQUIREMENTS_LEDGER_JSON:\n",
        )
        self.assertEqual(len(source_items), 2)
        self.assertIn(source_items[0]["id"], validation_prompt)
        self.assertIn("ORIGINAL_PROJECT_DESCRIPTION:", validation_prompt)

    def test_token_budget_subtracts_margin_and_reserved_output(self):
        budget = TokenBudgetConfig(
            context_window_tokens=3100,
            safety_margin_tokens=100,
        )
        stage = next(
            stage for stage in STAGES if stage.id is StageId.ARCHITECTURE_DESIGN
        )
        generation = stage.substages[1]
        self.assertEqual(budget.available_input_tokens(generation.max_tokens), 1000)
        counted = enforce_prompt_budget(
            "system",
            "prompt",
            stage=stage,
            substage=generation,
            budget=budget,
            token_counter=FixedTokenCounter(1000),
        )
        self.assertEqual(counted.count, 1000)

    def test_token_counts_are_logged_for_each_substage(self):
        provider = RecordingProvider()
        with self.assertLogs("backend.workflow_context", level="INFO") as captured:
            report = run_workflow(
                provider,
                PROJECT_DESCRIPTION,
                token_budget=TokenBudgetConfig(),
                token_counter=FixedTokenCounter(100),
            )
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        prompt_logs = [
            line for line in captured.output if "Workflow prompt budget" in line
        ]
        self.assertEqual(len(prompt_logs), 21)
        self.assertTrue(
            any(
                "stage=architecture_design substage=generation" in line
                and "reserved_output_tokens=2000" in line
                for line in prompt_logs
            )
        )

    def test_context_is_not_reduced_when_it_fits(self):
        provider = RecordingProvider()
        report = run_workflow(
            provider,
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(),
            token_counter=FixedTokenCounter(100),
        )
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(report.token_usage.rejected_before_api, 0)

    def test_oversized_context_is_reduced_before_provider_call(self):
        provider = RecordingProvider(
            output_overrides={
                (StageId.PROJECT_ANALYSIS, "generation"): {
                    "functional_requirements": [
                        {
                            "description": "Users must be able to export reports.",
                            "priority": "high",
                        }
                    ]
                }
            }
        )
        report = run_workflow(
            provider,
            "Users must be able to export reports.",
            token_budget=TokenBudgetConfig(
                context_window_tokens=5000,
                safety_margin_tokens=100,
            ),
            token_counter=MarkerTokenCounter(),
        )
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        validation_prompt = next(
            prompt
            for prompt in provider.prompts
            if "STAGE_ID: project_analysis" in prompt
            and "SUBSTAGE: validation" in prompt
        )
        self.assertNotIn('"source_excerpt":', validation_prompt)
        self.assertIn("source_reference", validation_prompt)
        self.assertIn("req-functional-", validation_prompt)
        self.assertEqual(report.token_usage.rejected_before_api, 0)

    def test_invalid_json_retry_obeys_same_budget_and_is_not_sent_if_oversized(self):
        provider = RecordingProvider(
            response_sequences={
                (StageId.PROJECT_ANALYSIS, "analysis"): [
                    "not json",
                    '{"summary":"Should not be requested"}',
                ]
            }
        )
        report = run_workflow(
            provider,
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(
                context_window_tokens=3600,
                safety_margin_tokens=100,
            ),
            token_counter=RetryLimitTokenCounter(),
        )
        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.failed_stage.substage, "analysis")
        self.assertIn("effective_input_limit=2600", report.failed_stage.description)
        self.assertEqual(len(provider.prompts), 1)
        self.assertEqual(report.token_usage.requests_sent, 1)
        self.assertEqual(report.token_usage.rejected_before_api, 1)
        self.assertEqual(report.token_usage.requests[1].attempt_number, 2)
        self.assertEqual(
            report.token_usage.requests[1].request_status,
            "budget_rejected",
        )
        self.assertEqual(
            report.token_usage.requests[1].estimated_input_tokens,
            3000,
        )
        self.assertEqual(
            report.token_usage.requests[1].effective_input_limit,
            2600,
        )

    def test_actual_usage_and_retries_are_aggregated_separately_from_deliverables(self):
        provider = UsageRecordingProvider(
            response_sequences={
                (StageId.PROJECT_ANALYSIS, "analysis"): [
                    "not json",
                    '{"summary":"Recovered analysis"}',
                ]
            }
        )
        report = run_workflow(
            provider,
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(),
            token_counter=FixedTokenCounter(100),
        )
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        usage = report.token_usage
        self.assertEqual(usage.requests_sent, 22)
        self.assertEqual(usage.successful_requests, 22)
        self.assertEqual(usage.failed_requests, 0)
        self.assertEqual(usage.usage_reports, 22)
        self.assertEqual(usage.estimated_input_tokens, 22 * 100)
        self.assertEqual(usage.actual_input_tokens, 22 * 99)
        self.assertEqual(usage.actual_output_tokens, 22 * 17)
        self.assertEqual(
            usage.actual_total_tokens,
            22 * 116,
        )
        analysis_group = next(
            item
            for item in usage.by_substage
            if item.stage_id is StageId.PROJECT_ANALYSIS
            and item.substage == "analysis"
        )
        self.assertEqual(analysis_group.requests_sent, 2)
        self.assertEqual(
            [row.attempt_number for row in usage.requests[:2]],
            [1, 2],
        )
        self.assertNotIn("token_usage", report.completed_stages[0].generated_result.model_dump())

    def test_missing_api_usage_is_not_filled_with_estimates(self):
        class NoUsageProvider(RecordingProvider):
            def complete_with_usage(self, system_prompt, user_prompt, **kwargs):
                return ProviderCompletion(
                    content=self.complete(
                        system_prompt,
                        user_prompt,
                        max_tokens=kwargs["max_tokens"],
                    ),
                    model_identifier="mock-model",
                )

        report = run_workflow(
            NoUsageProvider(),
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(),
            token_counter=FixedTokenCounter(100),
        )
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        self.assertEqual(report.token_usage.requests_sent, 21)
        self.assertEqual(report.token_usage.usage_reports, 0)
        self.assertIsNone(report.token_usage.actual_input_tokens)
        self.assertEqual(report.token_usage.estimated_input_tokens, 21 * 100)

    def test_failed_api_request_does_not_record_successful_usage(self):
        class FailingUsageProvider(RecordingProvider):
            def complete_with_usage(self, system_prompt, user_prompt, **kwargs):
                raise RuntimeError("simulated API failure")

        report = run_workflow(
            FailingUsageProvider(),
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(),
            token_counter=FixedTokenCounter(100),
        )
        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(report.token_usage.requests_sent, 1)
        self.assertEqual(report.token_usage.failed_requests, 1)
        self.assertEqual(report.token_usage.successful_requests, 0)
        self.assertIsNone(report.token_usage.actual_input_tokens)

    def test_input_budget_expands_when_prompt_fits_model_context(self):
        provider = RecordingProvider()
        report = run_workflow(
            provider,
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(
                context_window_tokens=1_050_000,
                safety_margin_tokens=8_192,
            ),
            token_counter=FixedTokenCounter(9_000),
        )
        self.assertEqual(report.status, WorkflowRunStatus.COMPLETED)
        first_request = report.token_usage.requests[0]
        self.assertEqual(first_request.configured_input_limit, 8_000)
        self.assertEqual(first_request.effective_input_limit, 9_000)
        self.assertTrue(first_request.input_budget_expanded)

    def test_gpt_6_luna_cost_estimation_includes_cached_and_long_context_rates(self):
        short_cost = estimate_request_cost_usd(
            "gpt-6-luna",
            input_tokens=1_000,
            cached_input_tokens=400,
            output_tokens=200,
        )
        expected_short = (600 * 0.10 + 400 * 0.01 + 200 * 0.50) / 1_000_000
        self.assertAlmostEqual(short_cost, expected_short)

        long_cost = estimate_request_cost_usd(
            "gpt-6-luna",
            input_tokens=300_000,
            cached_input_tokens=100_000,
            output_tokens=10_000,
        )
        expected_long = (
            200_000 * 0.20 + 100_000 * 0.02 + 10_000 * 0.75
        ) / 1_000_000
        self.assertAlmostEqual(long_cost, expected_long)
        self.assertIsNone(
            estimate_request_cost_usd(
                "unknown-model",
                input_tokens=100,
                output_tokens=50,
            )
        )

    def test_usage_collector_aggregates_gpt_6_luna_cost_and_cached_tokens(self):
        collector = WorkflowUsageCollector(
            token_budget=TokenBudgetConfig(),
            provider_name="OpenAICompatibleProvider",
        )
        stage = STAGES[0]
        substage = stage.substages[0]
        collector.record(
            stage=stage,
            substage=substage,
            attempt_number=1,
            status="succeeded",
            request_sent=True,
            model_identifier="gpt-6-luna",
            estimated_input_tokens=1_000,
            effective_input_limit=8_000,
            token_count_method="test",
            actual_input_tokens=1_000,
            actual_output_tokens=200,
            actual_cached_input_tokens=400,
        )
        usage = collector.to_model()
        expected = (600 * 0.10 + 400 * 0.01 + 200 * 0.50) / 1_000_000
        self.assertAlmostEqual(usage.estimated_cost_usd, expected)
        self.assertEqual(usage.actual_cached_input_tokens, 400)
        self.assertAlmostEqual(
            usage.by_substage[0].estimated_cost_usd,
            expected,
        )

    def test_oversized_prompt_fails_before_provider_invocation(self):
        provider = RecordingProvider()
        report = run_workflow(
            provider,
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(
                context_window_tokens=3211,
                safety_margin_tokens=10,
            ),
            token_counter=FixedTokenCounter(3000),
        )
        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(provider.prompts, [])
        self.assertEqual(report.failed_stage.stage_id, StageId.PROJECT_ANALYSIS)
        self.assertEqual(report.failed_stage.substage, "analysis")
        self.assertIn("effective_input_limit=2301", report.failed_stage.description)
        self.assertEqual(report.token_usage.rejected_before_api, 1)

    def test_unrelated_dependency_data_is_not_serialized(self):
        context = self.build_context(
            StageId.API_DESIGN,
            SubstageName.ANALYSIS,
        )
        self.assertEqual(
            set(context["previous_stage_results"]),
            {
                StageId.PROJECT_ANALYSIS.value,
                StageId.ARCHITECTURE_DESIGN.value,
                StageId.DATABASE_DESIGN.value,
            },
        )
        self.assertNotIn(
            StageId.TECHNOLOGY_SELECTION.value,
            context["previous_stage_results"],
        )

    def test_development_plan_analysis_uses_planning_fields_only(self):
        context = self.build_context(
            StageId.DEVELOPMENT_PLAN,
            SubstageName.ANALYSIS,
        )
        previous = context["previous_stage_results"]

        project = previous[StageId.PROJECT_ANALYSIS.value]["generated_result"]
        self.assertEqual(
            set(project),
            {
                "project_overview",
                "project_type",
                "purpose",
                "technical_constraints",
                "business_constraints",
                "external_integrations",
                "complexity_assessment",
                "missing_information",
            },
        )
        self.assertNotIn("target_users", project)
        self.assertNotIn("main_features", project)
        self.assertNotIn("assumptions", project)

        technology = previous[StageId.TECHNOLOGY_SELECTION.value]["generated_result"]
        technology_choice = technology["technologies"][0]
        self.assertIn("recommended", technology_choice)
        self.assertIn("rationale", technology_choice)
        self.assertIn("limitations", technology_choice)
        self.assertIn("compatibility_notes", technology_choice)
        self.assertNotIn("description", technology_choice)
        self.assertNotIn("alternatives", technology_choice)
        self.assertNotIn("advantages", technology_choice)

        architecture = previous[StageId.ARCHITECTURE_DESIGN.value]["generated_result"]
        self.assertIn("architectural_style", architecture)
        self.assertIn("components", architecture)
        self.assertIn("connections", architecture)
        self.assertNotIn("scalability_considerations", architecture)
        self.assertNotIn("maintainability_considerations", architecture)

        database = previous[StageId.DATABASE_DESIGN.value]["generated_result"]
        self.assertIn("database_technology", database)
        self.assertIn("entities", database)
        self.assertIn("relationships", database)
        self.assertNotIn("indexes", database)
        self.assertNotIn("data_integrity_rules", database)
        self.assertNotIn("constraints", database["entities"][0]["fields"][0])

        api = previous[StageId.API_DESIGN.value]["generated_result"]
        self.assertIn("style", api)
        self.assertIn("base_path", api)
        self.assertIn("endpoints", api)
        endpoint = api["endpoints"][0]
        self.assertIn("authentication", endpoint)
        self.assertIn("authorization", endpoint)
        self.assertNotIn("parameters", endpoint)
        self.assertNotIn("request_schema", endpoint)
        self.assertNotIn("response_schema", endpoint)
        self.assertNotIn("documentation_requirements", api)

        security = previous[StageId.SECURITY_ANALYSIS.value]["generated_result"]
        self.assertIn("assessment_summary", security)
        self.assertIn("risks", security)
        self.assertIn("authentication_recommendations", security)
        self.assertIn("authorization_recommendations", security)
        self.assertNotIn("validation", security)
        self.assertNotIn("execution_metadata", security)

        self.assertTrue(context["source_requirements"])
        self.assertTrue(context["caveats"])

        for substage_name in (SubstageName.GENERATION, SubstageName.VALIDATION):
            detailed = self.build_context(StageId.DEVELOPMENT_PLAN, substage_name)
            detailed_previous = detailed["previous_stage_results"]
            detailed_technology = detailed_previous[StageId.TECHNOLOGY_SELECTION.value]["generated_result"]["technologies"][0]
            self.assertIn("description", detailed_technology)
            detailed_database = detailed_previous[StageId.DATABASE_DESIGN.value]["generated_result"]
            self.assertIn("indexes", detailed_database)
            detailed_api = detailed_previous[StageId.API_DESIGN.value]["generated_result"]["endpoints"][0]
            self.assertIn("request_schema", detailed_api)
            self.assertIn("response_schema", detailed_api)

    def test_development_plan_analysis_runs_special_reduction_first(self):
        profile = CONTEXT_PROFILES[(StageId.DEVELOPMENT_PLAN, SubstageName.ANALYSIS)]
        self.assertEqual(
            profile.safely_omittable_fields[0],
            "duplicate_dependency_caveat_descriptions",
        )

    def test_development_plan_analysis_duplicate_caveats_reduce_over_8000_context(self):
        context = self.build_context(
            StageId.DEVELOPMENT_PLAN,
            SubstageName.ANALYSIS,
        )
        stage = next(
            item for item in STAGES
            if item.id is StageId.DEVELOPMENT_PLAN
        )
        substage = stage.substages[0]
        description = context["source_requirements"][0]["description"]
        duplicate_caveats = [
            {
                "id": f"cav-development-plan-{index}",
                "kind": "finding",
                "description": description,
                "source_stage_id": StageId.SECURITY_ANALYSIS.value,
                "source_substage": "validation",
                "additional_sources": [],
                "severity": "high",
                "status": "unresolved",
                "related_requirement_ids": [
                    context["source_requirements"][0]["id"]
                ],
            }
            for index in range(240)
        ]
        context["caveats"] = duplicate_caveats

        original_prompt = _build_substage_prompt(stage, substage, context)
        original_count = Utf8ByteTokenCounter().count_input_tokens(
            SYSTEM_PROMPT,
            original_prompt,
        ).count
        self.assertGreater(original_count, 9872)

        profile = CONTEXT_PROFILES[
            (StageId.DEVELOPMENT_PLAN, SubstageName.ANALYSIS)
        ]
        reduced = reduce_stage_context(
            context,
            profile,
            "duplicate_dependency_caveat_descriptions",
        )
        validate_reduced_context(
            context,
            reduced,
            profile,
            ("duplicate_dependency_caveat_descriptions",),
        )
        reduced_prompt = _build_substage_prompt(stage, substage, reduced)
        reduced_count = Utf8ByteTokenCounter().count_input_tokens(
            SYSTEM_PROMPT,
            reduced_prompt,
        ).count

        self.assertLessEqual(reduced_count, 8000)
        self.assertLess(reduced_count, original_count)
        self.assertEqual(len(reduced["caveats"]), 1)
        caveat = reduced["caveats"][0]
        self.assertNotIn("description", caveat)
        self.assertIn("description_reference", caveat)
        self.assertEqual(
            caveat["related_requirement_ids"],
            [context["source_requirements"][0]["id"]],
        )
        self.assertEqual(caveat["source_stage_id"], StageId.SECURITY_ANALYSIS.value)
        self.assertEqual(caveat["severity"], "high")

        saved = original_count - reduced_count
        self.assertGreater(saved, 0)

    def test_model_and_server_capability_discovery_uses_model_metadata(self):
        CAPABILITY_CACHE.clear()

        class Models:
            def list(self, **kwargs):
                return SimpleNamespace(
                    data=[
                        SimpleNamespace(
                            id="test-model",
                            max_model_len=16384,
                            max_input_tokens=12000,
                            max_output_tokens=4096,
                        )
                    ]
                )

        client = SimpleNamespace(
            base_url="http://mock-vllm/v1",
            models=Models(),
        )
        capabilities = discover_model_capabilities(
            client,
            "test-model",
            timeout_seconds=0.1,
        )
        self.assertEqual(capabilities.server_context_limit, 16384)
        self.assertEqual(capabilities.provider_input_limit, 12000)
        self.assertEqual(capabilities.provider_output_limit, 4096)

    def test_unknown_model_metadata_uses_no_confirmed_context_limit(self):
        CAPABILITY_CACHE.clear()

        class Models:
            def list(self, **kwargs):
                return SimpleNamespace(data=[SimpleNamespace(id="unknown-model")])

        client = SimpleNamespace(
            base_url="http://mock-vllm/v1",
            models=Models(),
        )
        capabilities = discover_model_capabilities(
            client,
            "unknown-model",
            timeout_seconds=0.1,
        )
        self.assertIsNone(capabilities.model_context_limit)
        self.assertIsNone(capabilities.server_context_limit)
        self.assertIsNone(capabilities.provider_input_limit)
        self.assertIsNone(capabilities.provider_output_limit)

    def test_capability_discovery_cache_is_keyed_by_provider_and_model(self):
        CAPABILITY_CACHE.clear()

        class Models:
            calls = 0

            def list(self, **kwargs):
                Models.calls += 1
                return SimpleNamespace(
                    data=[
                        SimpleNamespace(
                            id="cached-model",
                            max_model_len=8192,
                            max_output_tokens=2048,
                        )
                    ]
                )

        client = SimpleNamespace(
            base_url="http://mock-vllm-a/v1",
            models=Models(),
        )
        first = discover_model_capabilities(client, "cached-model")
        second = discover_model_capabilities(client, "cached-model")
        self.assertIs(first, second)
        self.assertEqual(Models.calls, 1)

        other_client = SimpleNamespace(
            base_url="http://mock-vllm-b/v1",
            models=Models(),
        )
        discover_model_capabilities(other_client, "cached-model")
        self.assertEqual(Models.calls, 2)

    def test_capability_cache_normalizes_equivalent_base_url(self):
        CAPABILITY_CACHE.clear()

        class Models:
            calls = 0

            def list(self, **kwargs):
                Models.calls += 1
                return SimpleNamespace(
                    data=[
                        SimpleNamespace(
                            id="normalized-model",
                            max_output_tokens=2048,
                        )
                    ]
                )

        first_client = SimpleNamespace(
            base_url="https://api.example.com/v1",
            models=Models(),
        )
        second_client = SimpleNamespace(
            base_url="https://API.EXAMPLE.COM/v1/",
            models=Models(),
        )

        first = discover_model_capabilities(
            first_client,
            "normalized-model",
        )
        second = discover_model_capabilities(
            second_client,
            "normalized-model",
        )

        self.assertIs(first, second)
        self.assertEqual(Models.calls, 1)

    def test_gpt_6_luna_capabilities_use_official_limits_when_metadata_omits_them(self):
        CAPABILITY_CACHE.clear()

        class Models:
            def list(self, **kwargs):
                return SimpleNamespace(
                    data=[SimpleNamespace(id="gpt-6-luna")]
                )

        client = SimpleNamespace(
            base_url="https://api.openai.com/v1",
            models=Models(),
        )
        capabilities = discover_model_capabilities(
            client,
            "gpt-6-luna",
            timeout_seconds=0.1,
        )
        self.assertEqual(capabilities.model_context_limit, 1_050_000)
        self.assertEqual(capabilities.provider_output_limit, 128_000)
        self.assertIsNone(capabilities.provider_input_limit)

    def test_capability_cache_expires_instead_of_reusing_stale_limits(self):
        CAPABILITY_CACHE.clear()
        CAPABILITY_CACHE.ttl_seconds = 1.0

        class Models:
            calls = 0

            def list(self, **kwargs):
                Models.calls += 1
                return SimpleNamespace(
                    data=[
                        SimpleNamespace(
                            id="expiring-model",
                            max_model_len=8192,
                        )
                    ]
                )

        client = SimpleNamespace(
            base_url="http://mock-vllm-expiring/v1",
            models=Models(),
        )

        with patch(
            "backend.workflow_capabilities.monotonic",
            side_effect=[0.0, 0.5, 1.5, 1.6],
        ):
            first = discover_model_capabilities(
                client,
                "expiring-model",
                cache_ttl_seconds=1.0,
            )
            cached = discover_model_capabilities(
                client,
                "expiring-model",
                cache_ttl_seconds=1.0,
            )
            expired = discover_model_capabilities(
                client,
                "expiring-model",
                cache_ttl_seconds=1.0,
            )

        self.assertIs(first, cached)
        self.assertIsNotNone(expired)
        self.assertEqual(Models.calls, 2)

    def test_dynamic_budget_uses_lowest_known_limits_and_provider_output(self):
        budget = TokenBudgetConfig(
            context_window_tokens=32768,
            safety_margin_tokens=512,
            model_context_limit=20000,
            server_context_limit=8192,
            provider_input_limit=6000,
            provider_output_limit=4096,
        )
        stage = next(
            stage for stage in STAGES
            if stage.id is StageId.DEVELOPMENT_PLAN
        )
        generation = stage.substages[1]
        self.assertEqual(budget.effective_context_limit(), 8192)
        self.assertEqual(
            budget.effective_output_tokens(generation),
            generation.max_tokens,
        )
        self.assertEqual(
            budget.effective_input_tokens(generation),
            5080,
        )

    def test_explicit_budget_override_is_not_discarded_by_discovery(self):
        budget = TokenBudgetConfig(
            context_window_tokens=32768,
            safety_margin_tokens=512,
            provider_input_limit=7000,
            provider_output_limit=3000,
            max_context_reduction_attempts=2,
        )
        discovered = SimpleNamespace(
            model_context_limit=16384,
            server_context_limit=8192,
            provider_input_limit=5000,
            provider_output_limit=4096,
        )
        merged = budget.with_discovered_capabilities(discovered)
        self.assertEqual(merged.provider_input_limit, 5000)
        self.assertEqual(merged.provider_output_limit, 3000)
        self.assertEqual(merged.effective_context_limit(), 8192)
        self.assertEqual(merged.max_context_reduction_attempts, 2)

    def test_dynamic_budget_rejection_records_telemetry_before_provider_call(self):
        class DiscoveringProvider(RecordingProvider):
            def __init__(self):
                super().__init__()
                self.model = "dynamic-model"

            def discover_capabilities(self, *, timeout_seconds):
                return SimpleNamespace(
                    model_context_limit=10000,
                    server_context_limit=3000,
                    provider_input_limit=2000,
                    provider_output_limit=900,
                )

        provider = DiscoveringProvider()
        report = run_workflow(
            provider,
            PROJECT_DESCRIPTION,
            token_budget=TokenBudgetConfig(
                context_window_tokens=32768,
                safety_margin_tokens=100,
            ),
            token_counter=FixedTokenCounter(2500),
        )
        self.assertEqual(report.status, WorkflowRunStatus.FAILED)
        self.assertEqual(provider.prompts, [])
        self.assertEqual(report.token_usage.rejected_before_api, 1)
        record = report.token_usage.requests[0]
        self.assertEqual(record.server_context_limit, 3000)
        self.assertEqual(record.provider_input_limit, 2000)
        self.assertEqual(record.provider_output_limit, 900)
        self.assertEqual(record.effective_context_limit, 3000)
        self.assertEqual(record.reserved_output_tokens, 900)
        self.assertEqual(record.available_input_tokens, 2000)
        self.assertEqual(record.counting_status, "approximate")

    def test_provider_output_limit_reserves_less_input_but_is_not_expanded(self):
        budget = TokenBudgetConfig(
            context_window_tokens=5000,
            safety_margin_tokens=500,
            provider_output_limit=1000,
        )
        stage = next(
            stage for stage in STAGES
            if stage.id is StageId.ARCHITECTURE_DESIGN
        )
        generation = stage.substages[1]
        self.assertEqual(generation.max_tokens, 2000)
        self.assertEqual(budget.effective_output_tokens(generation), 1000)
        self.assertEqual(
            budget.available_input_tokens(
                budget.effective_output_tokens(generation)
            ),
            3500,
        )


if __name__ == "__main__":
    unittest.main()
