import copy
import hashlib
import logging
import os
import re
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Protocol

from pydantic import Field

import importlib

try:
    transformers = importlib.import_module("transformers")
    AutoTokenizer = transformers.AutoTokenizer
except ImportError:
    AutoTokenizer = None

from .workflow_definitions import STAGES, StageDefinition, SubstageDefinition
from .workflow_knowledge import strip_empty_kb_fields
from .workflow_models import (
    FindingSeverity,
    ProjectAnalysisOutput,
    StageId,
    StageResult,
    WorkflowModel,
)


logger = logging.getLogger(__name__)

DEFAULT_CONTEXT_WINDOW_TOKENS = 1_050_000
DEFAULT_CONTEXT_SAFETY_MARGIN_TOKENS = 512
DEFAULT_CONTEXT_MODEL = "gpt-6-luna"
CHAT_MESSAGE_OVERHEAD_TOKENS = 16
DEFAULT_MAX_CONTEXT_REDUCTION_ATTEMPTS = 3
DEFAULT_CAPABILITY_DISCOVERY_TIMEOUT_SECONDS = 2.0
DEFAULT_CAPABILITY_CACHE_TTL_SECONDS = 300.0


class RequirementType(str, Enum):
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non_functional"


class CaveatKind(str, Enum):
    ASSUMPTION = "assumption"
    CONSTRAINT = "constraint"
    WARNING = "warning"
    FINDING = "finding"


class CaveatStatus(str, Enum):
    ACTIVE = "active"
    UNRESOLVED = "unresolved"
    INFORMATIONAL = "informational"


class SubstageName(str, Enum):
    ANALYSIS = "analysis"
    GENERATION = "generation"
    VALIDATION = "validation"


class ContextConstructionError(ValueError):
    pass


class PromptBudgetExceeded(ValueError):
    pass


class SourceRequirement(WorkflowModel):
    id: str
    description: str
    priority: str
    requirement_type: RequirementType
    source_reference: str
    source_label: str
    source_excerpt: str | None = None
    related_requirement_ids: list[str] = Field(default_factory=list)


class SourceRequirementLedger(WorkflowModel):
    original_description: str
    requirements: list[SourceRequirement] = Field(default_factory=list)

    @classmethod
    def from_description(cls, description: str) -> "SourceRequirementLedger":
        return cls(original_description=description)

    def with_project_analysis(
        self,
        output: ProjectAnalysisOutput,
    ) -> "SourceRequirementLedger":
        requirements = list(self.requirements)
        used_ids = {requirement.id for requirement in requirements}
        duplicate_counts: dict[str, int] = {}

        for requirement_type, source_requirements in (
            (RequirementType.FUNCTIONAL, output.functional_requirements),
            (RequirementType.NON_FUNCTIONAL, output.non_functional_requirements),
        ):
            for requirement in source_requirements:
                normalized = " ".join(requirement.description.casefold().split())
                digest = hashlib.sha256(
                    f"{requirement_type.value}:{normalized}".encode("utf-8")
                ).hexdigest()[:12]
                base_id = f"req-{requirement_type.value}-{digest}"
                duplicate_counts[base_id] = duplicate_counts.get(base_id, 0) + 1
                requirement_id = base_id
                if duplicate_counts[base_id] > 1:
                    requirement_id = f"{base_id}-{duplicate_counts[base_id]}"
                while requirement_id in used_ids:
                    duplicate_counts[base_id] += 1
                    requirement_id = f"{base_id}-{duplicate_counts[base_id]}"
                used_ids.add(requirement_id)

                excerpt, source_reference = _find_source_excerpt(
                    self.original_description,
                    requirement.description,
                )
                requirements.append(
                    SourceRequirement(
                        id=requirement_id,
                        description=requirement.description,
                        priority=requirement.priority,
                        requirement_type=requirement_type,
                        source_reference=source_reference,
                        source_label=requirement.source,
                        source_excerpt=excerpt,
                    )
                )

        return self.model_copy(update={"requirements": requirements})


class CaveatSource(WorkflowModel):
    stage_id: StageId
    substage: SubstageName


class ContextCaveat(WorkflowModel):
    id: str
    kind: CaveatKind
    description: str
    source_stage_id: StageId
    source_substage: SubstageName
    additional_sources: list[CaveatSource] = Field(default_factory=list)
    severity: FindingSeverity | None = None
    status: CaveatStatus
    related_requirement_ids: list[str] = Field(default_factory=list)


class CaveatLedger(WorkflowModel):
    entries: list[ContextCaveat] = Field(default_factory=list)

    def with_stage_result(
        self,
        result: StageResult[Any],
        source_ledger: SourceRequirementLedger,
    ) -> "CaveatLedger":
        entries = list(self.entries)

        def add(
            kind: CaveatKind,
            description: str,
            source_substage: SubstageName,
            status: CaveatStatus,
            severity: FindingSeverity | None = None,
            related_ids: list[str] | None = None,
        ) -> None:
            cleaned = description.strip()
            if not cleaned:
                return
            related = list(dict.fromkeys(related_ids or []))
            normalized = " ".join(cleaned.casefold().split())
            for requirement in source_ledger.requirements:
                requirement_text = " ".join(
                    requirement.description.casefold().split()
                )
                if requirement.id in cleaned or (
                    requirement_text and requirement_text in normalized
                ):
                    related.append(requirement.id)
            related = list(dict.fromkeys(related))
            stable_key = (
                f"{kind.value}:{normalized}"
            )
            caveat_id = "cav-" + hashlib.sha256(
                stable_key.encode("utf-8")
            ).hexdigest()[:12]
            incoming = ContextCaveat(
                id=caveat_id,
                kind=kind,
                description=cleaned,
                source_stage_id=result.stage_id,
                source_substage=source_substage,
                severity=severity,
                status=status,
                related_requirement_ids=related,
            )
            existing_index = next(
                (
                    index
                    for index, existing in enumerate(entries)
                    if existing.id == caveat_id
                ),
                None,
            )
            if existing_index is None:
                entries.append(incoming)
                return

            existing = entries[existing_index]
            sources = [
                CaveatSource(
                    stage_id=existing.source_stage_id,
                    substage=existing.source_substage,
                ),
                *existing.additional_sources,
                CaveatSource(
                    stage_id=incoming.source_stage_id,
                    substage=incoming.source_substage,
                ),
            ]
            unique_sources: list[CaveatSource] = []
            seen_sources: set[tuple[StageId, SubstageName]] = set()
            for source in sources:
                source_key = (source.stage_id, source.substage)
                if source_key not in seen_sources:
                    seen_sources.add(source_key)
                    unique_sources.append(source)
            status_priority = {
                CaveatStatus.INFORMATIONAL: 0,
                CaveatStatus.ACTIVE: 1,
                CaveatStatus.UNRESOLVED: 2,
            }
            severity_priority = {
                None: 0,
                FindingSeverity.INFORMATIONAL: 1,
                FindingSeverity.NON_BLOCKING: 2,
                FindingSeverity.BLOCKING: 3,
            }
            strongest_severity = max(
                (existing.severity, incoming.severity),
                key=lambda item: severity_priority[item],
            )
            entries[existing_index] = existing.model_copy(
                update={
                    "additional_sources": unique_sources[1:],
                    "severity": strongest_severity,
                    "status": max(
                        (existing.status, incoming.status),
                        key=lambda item: status_priority[item],
                    ),
                    "related_requirement_ids": list(
                        dict.fromkeys(
                            existing.related_requirement_ids + related
                        )
                    ),
                }
            )

        for assumption in result.analysis.assumptions:
            add(
                CaveatKind.ASSUMPTION,
                assumption,
                SubstageName.ANALYSIS,
                CaveatStatus.ACTIVE,
            )
        for constraint in result.analysis.constraints:
            add(
                CaveatKind.CONSTRAINT,
                constraint,
                SubstageName.ANALYSIS,
                CaveatStatus.ACTIVE,
            )
        for assumption in getattr(result.generated_result, "assumptions", []):
            add(
                CaveatKind.ASSUMPTION,
                assumption,
                SubstageName.GENERATION,
                CaveatStatus.ACTIVE,
            )
        for assumption in result.validation.unresolved_assumptions:
            add(
                CaveatKind.ASSUMPTION,
                assumption,
                SubstageName.VALIDATION,
                CaveatStatus.UNRESOLVED,
            )
        for warning in result.validation.warnings:
            add(
                CaveatKind.WARNING,
                warning,
                SubstageName.VALIDATION,
                CaveatStatus.ACTIVE,
            )
        for warning in result.validation.unresolved_warnings:
            add(
                CaveatKind.WARNING,
                warning,
                SubstageName.VALIDATION,
                CaveatStatus.UNRESOLVED,
            )
        for finding in result.validation.findings:
            status = (
                CaveatStatus.INFORMATIONAL
                if finding.severity is FindingSeverity.INFORMATIONAL
                else CaveatStatus.UNRESOLVED
            )
            add(
                CaveatKind.FINDING,
                finding.description,
                SubstageName.VALIDATION,
                status,
                finding.severity,
                finding.related_requirement_ids,
            )
        for check in result.validation.checks:
            if check.details and check.status.value == "issue_found":
                add(
                    CaveatKind.FINDING,
                    check.details,
                    SubstageName.VALIDATION,
                    CaveatStatus.UNRESOLVED,
                )

        return self.model_copy(
            update={"entries": list({entry.id: entry for entry in entries}.values())}
        )


@dataclass(frozen=True)
class ContextProfile:
    stage_id: StageId
    substage: SubstageName
    required_source_requirement_types: tuple[RequirementType, ...]
    include_original_description: bool
    required_previous_fields: tuple[
        tuple[StageId, tuple[str, ...]], ...
    ]
    required_current_outputs: tuple[str, ...]
    relevant_caveat_kinds: tuple[CaveatKind, ...]
    safely_omittable_fields: tuple[str, ...]


ALL_REQUIREMENT_TYPES = (
    RequirementType.FUNCTIONAL,
    RequirementType.NON_FUNCTIONAL,
)
ALL_CAVEAT_KINDS = tuple(CaveatKind)

PROJECT_FACTS = (
    "generated_result.project_overview",
    "generated_result.project_type",
    "generated_result.purpose",
    "generated_result.target_users",
    "generated_result.main_features",
    "generated_result.technical_constraints",
    "generated_result.business_constraints",
    "generated_result.external_integrations",
    "generated_result.complexity_assessment",
    "generated_result.missing_information",
)

_PROJECT_FIELDS_BY_CONSUMER: dict[StageId, tuple[str, ...]] = {
    StageId.TECHNOLOGY_SELECTION: PROJECT_FACTS,
    StageId.ARCHITECTURE_DESIGN: PROJECT_FACTS,
    StageId.DATABASE_DESIGN: (
        "generated_result.project_overview",
        "generated_result.purpose",
        "generated_result.technical_constraints",
        "generated_result.business_constraints",
        "generated_result.external_integrations",
        "generated_result.missing_information",
    ),
    StageId.API_DESIGN: (
        "generated_result.project_overview",
        "generated_result.purpose",
        "generated_result.target_users",
        "generated_result.main_features",
        "generated_result.external_integrations",
        "generated_result.missing_information",
    ),
    StageId.SECURITY_ANALYSIS: (
        "generated_result.project_overview",
        "generated_result.purpose",
        "generated_result.target_users",
        "generated_result.technical_constraints",
        "generated_result.business_constraints",
        "generated_result.external_integrations",
    ),
    StageId.DEVELOPMENT_PLAN: (
        "generated_result.project_overview",
        "generated_result.project_type",
        "generated_result.purpose",
        "generated_result.technical_constraints",
        "generated_result.business_constraints",
        "generated_result.external_integrations",
        "generated_result.complexity_assessment",
        "generated_result.missing_information",
    ),
}

_TECHNOLOGY_FIELDS_BY_CONSUMER: dict[StageId, tuple[str, ...]] = {
    StageId.ARCHITECTURE_DESIGN: (
        "generated_result.technologies.category",
        "generated_result.technologies.recommended",
        "generated_result.technologies.description",
        "generated_result.technologies.rationale",
        "generated_result.technologies.advantages",
        "generated_result.technologies.limitations",
        "generated_result.technologies.compatibility_notes",
    ),
    StageId.DATABASE_DESIGN: (
        "generated_result.technologies.category",
        "generated_result.technologies.recommended",
        "generated_result.technologies.description",
        "generated_result.technologies.rationale",
        "generated_result.technologies.limitations",
        "generated_result.technologies.compatibility_notes",
    ),
    StageId.DEVELOPMENT_PLAN: (
        "generated_result.technologies.category",
        "generated_result.technologies.recommended",
        "generated_result.technologies.description",
        "generated_result.technologies.rationale",
        "generated_result.technologies.limitations",
        "generated_result.technologies.compatibility_notes",
    ),
}

_ARCHITECTURE_FIELDS_BY_CONSUMER: dict[StageId, tuple[str, ...]] = {
    StageId.DATABASE_DESIGN: (
        "generated_result.architectural_style",
        "generated_result.components.id",
        "generated_result.components.name",
        "generated_result.components.responsibility",
        "generated_result.components.technologies",
        "generated_result.connections.source_component_id",
        "generated_result.connections.target_component_id",
        "generated_result.connections.communication",
        "generated_result.connections.data_flow",
        "generated_result.external_integrations",
    ),
    StageId.API_DESIGN: (
        "generated_result.architectural_style",
        "generated_result.components.id",
        "generated_result.components.name",
        "generated_result.components.responsibility",
        "generated_result.components.technologies",
        "generated_result.connections.source_component_id",
        "generated_result.connections.target_component_id",
        "generated_result.connections.communication",
        "generated_result.external_integrations",
    ),
    StageId.SECURITY_ANALYSIS: (
        "generated_result.architectural_style",
        "generated_result.components.id",
        "generated_result.components.name",
        "generated_result.components.responsibility",
        "generated_result.components.technologies",
        "generated_result.connections.source_component_id",
        "generated_result.connections.target_component_id",
        "generated_result.connections.communication",
        "generated_result.connections.data_flow",
        "generated_result.external_integrations",
    ),
    StageId.DEVELOPMENT_PLAN: (
        "generated_result.architectural_style",
        "generated_result.components.id",
        "generated_result.components.name",
        "generated_result.components.responsibility",
        "generated_result.components.technologies",
        "generated_result.connections.source_component_id",
        "generated_result.connections.target_component_id",
        "generated_result.connections.communication",
        "generated_result.connections.data_flow",
        "generated_result.external_integrations",
    ),
}

_DATABASE_FIELDS_BY_CONSUMER: dict[StageId, tuple[str, ...]] = {
    StageId.API_DESIGN: (
        "generated_result.database_technology",
        "generated_result.entities.name",
        "generated_result.entities.purpose",
        "generated_result.entities.fields.name",
        "generated_result.entities.fields.data_type",
        "generated_result.entities.fields.nullable",
        "generated_result.entities.fields.primary_key",
        "generated_result.entities.fields.foreign_key",
        "generated_result.entities.fields.constraints",
        "generated_result.relationships",
    ),
    StageId.SECURITY_ANALYSIS: (
        "generated_result.database_technology",
        "generated_result.entities.name",
        "generated_result.entities.purpose",
        "generated_result.entities.fields.name",
        "generated_result.entities.fields.data_type",
        "generated_result.entities.fields.nullable",
        "generated_result.entities.fields.constraints",
        "generated_result.relationships",
        "generated_result.data_integrity_rules",
    ),
    StageId.DEVELOPMENT_PLAN: (
        "generated_result.database_technology",
        "generated_result.entities.name",
        "generated_result.entities.purpose",
        "generated_result.entities.fields.name",
        "generated_result.entities.fields.data_type",
        "generated_result.entities.fields.nullable",
        "generated_result.entities.fields.primary_key",
        "generated_result.entities.fields.foreign_key",
        "generated_result.entities.fields.constraints",
        "generated_result.relationships",
        "generated_result.indexes",
        "generated_result.data_integrity_rules",
    ),
}

_API_FIELDS_BY_CONSUMER: dict[StageId, tuple[str, ...]] = {
    StageId.SECURITY_ANALYSIS: (
        "generated_result.style",
        "generated_result.base_path",
        "generated_result.endpoints.method",
        "generated_result.endpoints.path",
        "generated_result.endpoints.purpose",
        "generated_result.endpoints.parameters",
        "generated_result.endpoints.request_schema",
        "generated_result.endpoints.response_schema",
        "generated_result.endpoints.authentication",
        "generated_result.endpoints.authorization",
        "generated_result.endpoints.status_codes",
    ),
    StageId.DEVELOPMENT_PLAN: (
        "generated_result.style",
        "generated_result.base_path",
        "generated_result.endpoints.method",
        "generated_result.endpoints.path",
        "generated_result.endpoints.purpose",
        "generated_result.endpoints.parameters",
        "generated_result.endpoints.request_schema",
        "generated_result.endpoints.response_schema",
        "generated_result.endpoints.status_codes",
        "generated_result.endpoints.authentication",
        "generated_result.endpoints.authorization",
        "generated_result.not_applicable_reason",
    ),
}

_SECURITY_FIELDS_BY_CONSUMER: dict[StageId, tuple[str, ...]] = {
    StageId.DEVELOPMENT_PLAN: (
        "generated_result.assessment_summary",
        "generated_result.risks.title",
        "generated_result.risks.classification",
        "generated_result.risks.severity",
        "generated_result.risks.impact",
        "generated_result.risks.mitigation",
        "generated_result.risks.related_components",
        "generated_result.authentication_recommendations",
        "generated_result.authorization_recommendations",
        "generated_result.data_protection_recommendations",
        "generated_result.security_monitoring_recommendations",
    ),
}

_PREVIOUS_FIELDS: dict[
    tuple[StageId, StageId],
    tuple[str, ...],
] = {}

for consumer_id, project_fields in _PROJECT_FIELDS_BY_CONSUMER.items():
    _PREVIOUS_FIELDS[(consumer_id, StageId.PROJECT_ANALYSIS)] = project_fields
for consumer_id, technology_fields in _TECHNOLOGY_FIELDS_BY_CONSUMER.items():
    _PREVIOUS_FIELDS[(consumer_id, StageId.TECHNOLOGY_SELECTION)] = (
        technology_fields
    )
for consumer_id, architecture_fields in _ARCHITECTURE_FIELDS_BY_CONSUMER.items():
    _PREVIOUS_FIELDS[(consumer_id, StageId.ARCHITECTURE_DESIGN)] = (
        architecture_fields
    )
for consumer_id, database_fields in _DATABASE_FIELDS_BY_CONSUMER.items():
    _PREVIOUS_FIELDS[(consumer_id, StageId.DATABASE_DESIGN)] = database_fields
for consumer_id, api_fields in _API_FIELDS_BY_CONSUMER.items():
    _PREVIOUS_FIELDS[(consumer_id, StageId.API_DESIGN)] = api_fields
for consumer_id, security_fields in _SECURITY_FIELDS_BY_CONSUMER.items():
    _PREVIOUS_FIELDS[(consumer_id, StageId.SECURITY_ANALYSIS)] = security_fields

# Development Plan analysis needs planning-level facts, not every implementation
# detail. Generation and validation continue to receive the full projections in
# _PREVIOUS_FIELDS so the final roadmap and its review retain technical precision.
_DEVELOPMENT_PLAN_ANALYSIS_FIELDS_BY_DEPENDENCY: dict[StageId, tuple[str, ...]] = {
    StageId.PROJECT_ANALYSIS: _PROJECT_FIELDS_BY_CONSUMER[StageId.DEVELOPMENT_PLAN],
    StageId.TECHNOLOGY_SELECTION: (
        "generated_result.technologies.category",
        "generated_result.technologies.recommended",
        "generated_result.technologies.rationale",
        "generated_result.technologies.limitations",
        "generated_result.technologies.compatibility_notes",
    ),
    StageId.ARCHITECTURE_DESIGN: (
        "generated_result.architectural_style",
        "generated_result.components.id",
        "generated_result.components.name",
        "generated_result.components.responsibility",
        "generated_result.components.technologies",
        "generated_result.connections.source_component_id",
        "generated_result.connections.target_component_id",
        "generated_result.connections.communication",
        "generated_result.connections.data_flow",
        "generated_result.external_integrations",
    ),
    StageId.DATABASE_DESIGN: (
        "generated_result.database_technology",
        "generated_result.entities.name",
        "generated_result.entities.purpose",
        "generated_result.entities.fields.name",
        "generated_result.entities.fields.data_type",
        "generated_result.relationships",
    ),
    StageId.API_DESIGN: (
        "generated_result.style",
        "generated_result.base_path",
        "generated_result.endpoints.method",
        "generated_result.endpoints.path",
        "generated_result.endpoints.purpose",
        "generated_result.endpoints.authentication",
        "generated_result.endpoints.authorization",
    ),
    StageId.SECURITY_ANALYSIS: _SECURITY_FIELDS_BY_CONSUMER[StageId.DEVELOPMENT_PLAN],
}

_OMITTABLE_FIELDS: dict[StageId, tuple[str, ...]] = {
    stage_id: (
        "duplicate_requirement_excerpts",
        "duplicate_controller_dependency_ids",
        "empty_optional_collections",
    )
    for stage_id in StageId
}

_DEVELOPMENT_PLAN_ANALYSIS_REDUCTIONS = (
    "duplicate_dependency_caveat_descriptions",
)


def _build_profiles() -> dict[tuple[StageId, SubstageName], ContextProfile]:
    profiles: dict[tuple[StageId, SubstageName], ContextProfile] = {}
    for stage in STAGES:
        previous_fields = tuple(
            (
                dependency_id,
                _PREVIOUS_FIELDS[(stage.id, dependency_id)],
            )
            for dependency_id in stage.dependencies
        )
        for substage in stage.substages:
            substage_name = SubstageName(substage.name)
            substage_previous_fields = previous_fields
            if (
                stage.id is StageId.DEVELOPMENT_PLAN
                and substage_name is SubstageName.ANALYSIS
            ):
                substage_previous_fields = tuple(
                    (dependency_id, _DEVELOPMENT_PLAN_ANALYSIS_FIELDS_BY_DEPENDENCY[dependency_id])
                    for dependency_id in stage.dependencies
                )
            current_outputs = {
                SubstageName.ANALYSIS: (),
                SubstageName.GENERATION: ("analysis",),
                SubstageName.VALIDATION: ("analysis", "generated_result"),
            }[substage_name]
            profile = ContextProfile(
                stage_id=stage.id,
                substage=substage_name,
                required_source_requirement_types=ALL_REQUIREMENT_TYPES,
                include_original_description=(
                    stage.id is StageId.PROJECT_ANALYSIS
                    or substage_name is SubstageName.VALIDATION
                ),
                required_previous_fields=substage_previous_fields,
                required_current_outputs=current_outputs,
                relevant_caveat_kinds=ALL_CAVEAT_KINDS,
                safely_omittable_fields=(
                    _DEVELOPMENT_PLAN_ANALYSIS_REDUCTIONS
                    + _OMITTABLE_FIELDS[stage.id]
                    if stage.id is StageId.DEVELOPMENT_PLAN
                    and substage_name is SubstageName.ANALYSIS
                    else _OMITTABLE_FIELDS[stage.id]
                ),
            )
            profiles[(stage.id, substage_name)] = profile
    return profiles


CONTEXT_PROFILES = _build_profiles()


def _find_source_excerpt(
    original_description: str,
    requirement_text: str,
) -> tuple[str | None, str]:
    exact = re.search(re.escape(requirement_text.strip()), original_description, re.I)
    if exact:
        line_number = original_description[: exact.start()].count("\n") + 1
        return (
            original_description[exact.start() : exact.end()],
            f"project_description#line={line_number}",
        )
    return None, "project_description"


def _substage_name(
    substage: SubstageDefinition | SubstageName | str,
) -> SubstageName:
    return SubstageName(substage.name if isinstance(substage, SubstageDefinition) else substage)


_MISSING = object()


def _select_path(value: Any, parts: tuple[str, ...]) -> Any:
    if not parts:
        return value
    if isinstance(value, list):
        selected = [_select_path(item, parts) for item in value]
        return [item for item in selected if item is not _MISSING]
    if not isinstance(value, dict) or parts[0] not in value:
        return _MISSING
    selected = _select_path(value[parts[0]], parts[1:])
    if selected is _MISSING:
        return _MISSING
    return {parts[0]: selected}


def _merge_projection(target: dict[str, Any], fragment: dict[str, Any]) -> None:
    for key, value in fragment.items():
        existing = target.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            _merge_projection(existing, value)
        elif isinstance(existing, list) and isinstance(value, list):
            for index, item in enumerate(value):
                if index >= len(existing):
                    existing.append(item)
                elif isinstance(existing[index], dict) and isinstance(item, dict):
                    _merge_projection(existing[index], item)
                else:
                    existing[index] = item
        else:
            target[key] = value


def build_stage_context(
    stage: StageDefinition,
    substage: SubstageDefinition | SubstageName | str,
    source_ledger: SourceRequirementLedger,
    dependency_results: dict[StageId, StageResult[Any]],
    current_analysis: Any | None = None,
    current_generated_result: WorkflowModel | None = None,
    caveat_ledger: CaveatLedger | None = None,
    knowledge_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    substage_id = _substage_name(substage)
    profile = CONTEXT_PROFILES.get((stage.id, substage_id))
    if profile is None:
        raise ContextConstructionError(
            f"No context profile exists for {stage.id.value}/{substage_id.value}."
        )

    profile_dependency_ids = tuple(
        dependency_id for dependency_id, _ in profile.required_previous_fields
    )
    if profile_dependency_ids != stage.dependencies:
        raise ContextConstructionError(
            f"Context profile dependencies do not match {stage.id.value}."
        )
    missing_dependencies = set(stage.dependencies) - dependency_results.keys()
    if missing_dependencies:
        missing = ", ".join(sorted(item.value for item in missing_dependencies))
        raise ContextConstructionError(
            f"Context is missing declared dependencies for {stage.id.value}: {missing}."
        )

    current_values = {
        "analysis": current_analysis,
        "generated_result": current_generated_result,
    }
    missing_current = [
        key
        for key in profile.required_current_outputs
        if current_values[key] is None
    ]
    if missing_current:
        raise ContextConstructionError(
            f"{stage.id.value}/{substage_id.value} requires current outputs: "
            f"{', '.join(missing_current)}."
        )

    source_requirements = [
        requirement.model_dump(mode="json")
        for requirement in source_ledger.requirements
        if requirement.requirement_type
        in profile.required_source_requirement_types
    ]
    previous_context: dict[str, Any] = {}
    for dependency_id, fields in profile.required_previous_fields:
        result = dependency_results[dependency_id]
        if result.stage_id is not dependency_id:
            raise ContextConstructionError(
                f"Dependency key {dependency_id.value} contains "
                f"{result.stage_id.value}."
            )
        if result.validation_outcome.value != "passed":
            raise ContextConstructionError(
                f"Dependency {dependency_id.value} has not passed validation."
            )
        result_data = result.model_dump(mode="json")
        projection: dict[str, Any] = {}
        for field_path in fields:
            fragment = _select_path(result_data, tuple(field_path.split(".")))
            if fragment is not _MISSING:
                _merge_projection(projection, fragment)
        previous_context[dependency_id.value] = {
            "validation_outcome": result.validation_outcome.value,
            **projection,
        }

    relevant_caveat_sources = _transitive_dependency_ids(stage)
    caveats = [
        caveat.model_dump(mode="json")
        for caveat in (caveat_ledger or CaveatLedger()).entries
        if (
            caveat.source_stage_id in relevant_caveat_sources
            or any(
                source.stage_id in relevant_caveat_sources
                for source in caveat.additional_sources
            )
        )
        and caveat.kind in profile.relevant_caveat_kinds
    ]

    context: dict[str, Any] = {
        "stage_id": stage.id.value,
        "stage_name": stage.name,
        "substage": substage_id.value,
        "controller_dependencies": [item.value for item in stage.dependencies],
        "source_requirements": source_requirements,
        "previous_stage_results": previous_context,
        "caveats": caveats,
    }
    if profile.include_original_description:
        context["original_project_description"] = source_ledger.original_description
    if "analysis" in profile.required_current_outputs:
        analysis_data = (
            current_analysis.model_dump(mode="json")
            if hasattr(current_analysis, "model_dump")
            else dict(current_analysis)
        )
        analysis_data["relevant_previous_stage_ids"] = [
            dependency.value for dependency in stage.dependencies
        ]
        context["current_stage_analysis"] = analysis_data
    if "generated_result" in profile.required_current_outputs:
        generated_dump = current_generated_result.model_dump(mode="json")
        if stage.id is StageId.TECHNOLOGY_SELECTION:
            generated_dump = strip_empty_kb_fields(generated_dump)
        context["current_stage_generated_result"] = generated_dump
    if knowledge_context is not None and stage.id is StageId.TECHNOLOGY_SELECTION:
        # Only runs with a Knowledge Base mode carry this key; baseline contexts
        # stay exactly as they were before retrieval existed.
        context["knowledge_base"] = knowledge_context
    return context


def _transitive_dependency_ids(stage: StageDefinition) -> set[StageId]:
    stages_by_id = {definition.id: definition for definition in STAGES}
    ancestors: set[StageId] = set()
    pending = list(stage.dependencies)
    while pending:
        dependency_id = pending.pop()
        if dependency_id in ancestors:
            continue
        ancestors.add(dependency_id)
        pending.extend(stages_by_id[dependency_id].dependencies)
    return ancestors


def _remove_empty_collections(value: Any) -> Any:
    if isinstance(value, dict):
        reduced: dict[str, Any] = {}
        for key, item in value.items():
            item = _remove_empty_collections(item)
            if isinstance(item, (dict, list)) and not item:
                continue
            reduced[key] = item
        return reduced
    if isinstance(value, list):
        reduced_items = []
        for item in value:
            item = _remove_empty_collections(item)
            if isinstance(item, (dict, list)) and not item:
                continue
            reduced_items.append(item)
        return reduced_items
    return value


def _iter_context_text_fields(value: Any, path: str):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _iter_context_text_fields(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _iter_context_text_fields(child, f"{path}[{index}]")
    elif isinstance(value, str) and len(value) >= 32:
        yield path, value


def _dependency_text_references(context: dict[str, Any]) -> dict[str, str]:
    references: dict[str, str] = {}
    for requirement in context.get("source_requirements", []):
        requirement_id = requirement.get("id")
        if requirement_id:
            base = f"source_requirements[id={requirement_id}]"
            for field in ("description", "source_excerpt"):
                value = requirement.get(field)
                if isinstance(value, str) and len(value) >= 32:
                    references.setdefault(value, f"{base}.{field}")
    for stage_id, result in context.get("previous_stage_results", {}).items():
        for path, value in _iter_context_text_fields(
            result,
            f"previous_stage_results.{stage_id}",
        ):
            references.setdefault(value, path)
    return references


def reduce_stage_context(
    context: dict[str, Any],
    profile: ContextProfile,
    reduction_name: str,
) -> dict[str, Any]:
    """Return a reduced handoff copy using one declared safe reduction."""
    if reduction_name not in profile.safely_omittable_fields:
        raise ContextConstructionError(
            f"Context reduction {reduction_name!r} is not allowed for "
            f"{profile.stage_id.value}/{profile.substage.value}."
        )

    reduced = copy.deepcopy(context)
    if reduction_name == "duplicate_requirement_excerpts":
        for requirement in reduced["source_requirements"]:
            if requirement.get("source_excerpt") == requirement.get(
                "description"
            ):
                requirement.pop("source_excerpt", None)
    elif reduction_name == "duplicate_controller_dependency_ids":
        analysis = reduced.get("current_stage_analysis")
        if isinstance(analysis, dict):
            analysis.pop("relevant_previous_stage_ids", None)
    elif reduction_name == "empty_optional_collections":
        reduced["previous_stage_results"] = _remove_empty_collections(
            reduced["previous_stage_results"]
        )
        if "current_stage_analysis" in reduced:
            reduced["current_stage_analysis"] = _remove_empty_collections(
                reduced["current_stage_analysis"]
            )
    elif reduction_name == "duplicate_dependency_caveat_descriptions":
        references = _dependency_text_references(reduced)
        for caveat in reduced.get("caveats", []):
            description = caveat.get("description")
            reference = references.get(description)
            if reference is not None:
                caveat.pop("description", None)
                caveat["description_reference"] = reference
        grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
        for caveat in reduced.get("caveats", []):
            identity = (
                caveat.get("kind"),
                caveat.get("description_reference"),
                caveat.get("description"),
                caveat.get("severity"),
                caveat.get("status"),
            )
            existing = grouped.get(identity)
            if existing is None:
                grouped[identity] = copy.deepcopy(caveat)
                continue
            existing_sources = {
                (
                    source.get("stage_id"),
                    source.get("substage"),
                )
                for source in existing.get("additional_sources", [])
            }
            incoming_sources = list(existing.get("additional_sources", []))
            first_source = (
                existing.get("source_stage_id"),
                existing.get("source_substage"),
            )
            existing_sources.add(first_source)
            for source_stage_id, source_substage in (
                (
                    caveat.get("source_stage_id"),
                    caveat.get("source_substage"),
                ),
                *(
                    (source.get("stage_id"), source.get("substage"))
                    for source in caveat.get("additional_sources", [])
                ),
            ):
                source_key = (source_stage_id, source_substage)
                if source_key not in existing_sources:
                    existing_sources.add(source_key)
                    incoming_sources.append(
                        {
                            "stage_id": source_stage_id,
                            "substage": source_substage,
                        }
                    )
            existing["additional_sources"] = incoming_sources
            existing["related_requirement_ids"] = list(
                dict.fromkeys(
                    existing.get("related_requirement_ids", [])
                    + caveat.get("related_requirement_ids", [])
                )
            )
        reduced["caveats"] = list(grouped.values())
    else:
        raise ContextConstructionError(
            f"Unknown context reduction {reduction_name!r}."
        )
    return reduced


def validate_reduced_context(
    original: dict[str, Any],
    reduced: dict[str, Any],
    profile: ContextProfile,
    applied_reductions: tuple[str, ...],
) -> None:
    """Reject reductions that remove required content or provenance."""
    expected = copy.deepcopy(original)
    for reduction_name in applied_reductions:
        expected = reduce_stage_context(expected, profile, reduction_name)
    if expected != reduced:
        raise ContextConstructionError(
            f"Reduced context for {profile.stage_id.value}/"
            f"{profile.substage.value} did not preserve mandatory information."
        )
    if original.get("source_requirements") and reduced.get("source_requirements"):
        original_ids = [item["id"] for item in original["source_requirements"]]
        reduced_ids = [item["id"] for item in reduced["source_requirements"]]
        if original_ids != reduced_ids:
            raise ContextConstructionError(
                "Context reduction changed source requirement IDs."
            )
    original_caveats = original.get("caveats", [])
    reduced_caveats = reduced.get("caveats", [])
    if "duplicate_dependency_caveat_descriptions" not in applied_reductions:
        if len(original_caveats) != len(reduced_caveats):
            raise ContextConstructionError("Context reduction removed caveats.")
        references = _dependency_text_references(original)
        for original_caveat, reduced_caveat in zip(
            original_caveats,
            reduced_caveats,
        ):
            expected_caveat = copy.deepcopy(original_caveat)
            reference = reduced_caveat.get("description_reference")
            if reference is not None:
                description = expected_caveat.pop("description", None)
                if (
                    description is None
                    or references.get(description) != reference
                    or reduced_caveat.get("description") is not None
                ):
                    raise ContextConstructionError(
                        "Caveat description reference does not preserve its exact text."
                    )
                expected_caveat["description_reference"] = reference
            if expected_caveat != reduced_caveat:
                raise ContextConstructionError(
                    "Context reduction changed caveat provenance or severity."
                )
    if original.get("current_stage_generated_result") != reduced.get(
        "current_stage_generated_result"
    ):
        raise ContextConstructionError(
            "Context reduction changed the complete current generated result."
        )


@dataclass(frozen=True)
class TokenBudgetConfig:
    context_window_tokens: int = DEFAULT_CONTEXT_WINDOW_TOKENS
    safety_margin_tokens: int = DEFAULT_CONTEXT_SAFETY_MARGIN_TOKENS
    model_context_limit: int | None = None
    server_context_limit: int | None = None
    provider_input_limit: int | None = None
    provider_output_limit: int | None = None
    max_context_reduction_attempts: int = DEFAULT_MAX_CONTEXT_REDUCTION_ATTEMPTS
    capability_discovery_timeout_seconds: float = DEFAULT_CAPABILITY_DISCOVERY_TIMEOUT_SECONDS
    capability_cache_ttl_seconds: float = DEFAULT_CAPABILITY_CACHE_TTL_SECONDS

    def __post_init__(self) -> None:
        if (
            not isinstance(self.context_window_tokens, int)
            or isinstance(self.context_window_tokens, bool)
        ):
            raise ValueError("Context window must be a positive integer token count.")
        if (
            not isinstance(self.safety_margin_tokens, int)
            or isinstance(self.safety_margin_tokens, bool)
        ):
            raise ValueError("Context safety margin must be a non-negative integer.")
        if self.context_window_tokens <= 0:
            raise ValueError("Context window must be a positive token count.")
        if self.safety_margin_tokens < 0:
            raise ValueError("Context safety margin must be non-negative.")
        if self.safety_margin_tokens >= self.context_window_tokens:
            raise ValueError("Context safety margin must be smaller than the context window.")
        for name, value in (
            ("Model context limit", self.model_context_limit),
            ("Server context limit", self.server_context_limit),
            ("Provider input limit", self.provider_input_limit),
            ("Provider output limit", self.provider_output_limit),
        ):
            if value is not None and (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
            ):
                raise ValueError(f"{name} must be a positive integer.")
        if (
            not isinstance(self.max_context_reduction_attempts, int)
            or isinstance(self.max_context_reduction_attempts, bool)
            or self.max_context_reduction_attempts < 0
        ):
            raise ValueError("Maximum context reduction attempts must be non-negative.")
        if (
            not isinstance(self.capability_discovery_timeout_seconds, (int, float))
            or isinstance(self.capability_discovery_timeout_seconds, bool)
            or self.capability_discovery_timeout_seconds <= 0
        ):
            raise ValueError("Capability discovery timeout must be positive.")
        if (
            not isinstance(self.capability_cache_ttl_seconds, (int, float))
            or isinstance(self.capability_cache_ttl_seconds, bool)
            or self.capability_cache_ttl_seconds < 0
        ):
            raise ValueError("Capability cache TTL must be non-negative.")

    @classmethod
    def from_environment(
        cls,
        model_name: str | None = None,
    ) -> "TokenBudgetConfig":
        configured_window = os.getenv("LLM_CONTEXT_WINDOW_TOKENS")
        if configured_window is None:
            configured_window = str(DEFAULT_CONTEXT_WINDOW_TOKENS)
        try:
            context_window = int(configured_window)
        except ValueError as error:
            raise ValueError(
                "LLM_CONTEXT_WINDOW_TOKENS must be a positive integer."
            ) from error
        try:
            safety_margin = int(
                os.getenv(
                    "LLM_CONTEXT_SAFETY_MARGIN_TOKENS",
                    str(DEFAULT_CONTEXT_SAFETY_MARGIN_TOKENS),
                )
            )
        except ValueError as error:
            raise ValueError(
                "LLM_CONTEXT_SAFETY_MARGIN_TOKENS must be a non-negative integer."
            ) from error
        def optional_positive_int(name: str) -> int | None:
            raw = os.getenv(name)
            if raw is None:
                return None
            try:
                value = int(raw)
            except ValueError as error:
                raise ValueError(f"{name} must be a positive integer.") from error
            if value <= 0:
                raise ValueError(f"{name} must be a positive integer.")
            return value

        try:
            max_reductions = int(
                os.getenv(
                    "LLM_MAX_CONTEXT_REDUCTION_ATTEMPTS",
                    str(DEFAULT_MAX_CONTEXT_REDUCTION_ATTEMPTS),
                )
            )
        except ValueError as error:
            raise ValueError(
                "LLM_MAX_CONTEXT_REDUCTION_ATTEMPTS must be a non-negative integer."
            ) from error
        try:
            discovery_timeout = float(
                os.getenv(
                    "LLM_CAPABILITY_DISCOVERY_TIMEOUT_SECONDS",
                    str(DEFAULT_CAPABILITY_DISCOVERY_TIMEOUT_SECONDS),
                )
            )
        except ValueError as error:
            raise ValueError(
                "LLM_CAPABILITY_DISCOVERY_TIMEOUT_SECONDS must be positive."
            ) from error
        try:
            capability_cache_ttl = float(
                os.getenv(
                    "LLM_CAPABILITY_CACHE_TTL_SECONDS",
                    str(DEFAULT_CAPABILITY_CACHE_TTL_SECONDS),
                )
            )
        except ValueError as error:
            raise ValueError(
                "LLM_CAPABILITY_CACHE_TTL_SECONDS must be non-negative."
            ) from error
        return cls(
            context_window,
            safety_margin,
            model_context_limit=optional_positive_int(
                "LLM_MODEL_CONTEXT_WINDOW_TOKENS"
            ),
            server_context_limit=optional_positive_int(
                "LLM_SERVER_CONTEXT_WINDOW_TOKENS"
            ),
            provider_input_limit=optional_positive_int(
                "LLM_PROVIDER_INPUT_LIMIT_TOKENS"
            ),
            provider_output_limit=optional_positive_int(
                "LLM_PROVIDER_OUTPUT_LIMIT_TOKENS"
            ),
            max_context_reduction_attempts=max_reductions,
            capability_discovery_timeout_seconds=discovery_timeout,
            capability_cache_ttl_seconds=capability_cache_ttl,
        )

    def effective_context_limit(self) -> int:
        known = [
            self.context_window_tokens,
            *[
                value
                for value in (
                    self.model_context_limit,
                    self.server_context_limit,
                )
                if value is not None
            ],
        ]
        return min(known)

    def effective_output_tokens(self, substage: SubstageDefinition) -> int:
        if self.provider_output_limit is not None:
            return min(substage.max_tokens, self.provider_output_limit)
        return substage.max_tokens

    def with_discovered_capabilities(self, capabilities: Any) -> "TokenBudgetConfig":
        def lowest_configured(
            configured: int | None,
            discovered: int | None,
        ) -> int | None:
            known = [
                value
                for value in (configured, discovered)
                if value is not None
            ]
            return min(known) if known else None

        return replace(
            self,
            model_context_limit=lowest_configured(
                self.model_context_limit,
                getattr(capabilities, "model_context_limit", None),
            ),
            server_context_limit=lowest_configured(
                self.server_context_limit,
                getattr(capabilities, "server_context_limit", None),
            ),
            provider_input_limit=lowest_configured(
                self.provider_input_limit,
                getattr(capabilities, "provider_input_limit", None),
            ),
            provider_output_limit=lowest_configured(
                self.provider_output_limit,
                getattr(capabilities, "provider_output_limit", None),
            ),
        )

    def available_input_tokens(self, reserved_output_tokens: int) -> int:
        if reserved_output_tokens < 0:
            raise ValueError("Reserved output token count cannot be negative.")
        usable_context = (
            self.effective_context_limit() - self.safety_margin_tokens
        )
        if reserved_output_tokens > usable_context:
            raise ValueError(
                "Reserved output tokens exceed the model context window after "
                "the configured safety margin."
            )
        return (
            usable_context - reserved_output_tokens
        )

    def effective_input_tokens(
        self,
        substage: SubstageDefinition,
        *,
        allow_adaptive_expansion: bool = False,
    ) -> int:
        reserved_output = self.effective_output_tokens(substage)
        available_global = self.available_input_tokens(reserved_output)
        limits = [available_global]
        if not allow_adaptive_expansion:
            limits.append(substage.max_input_tokens)
        if self.provider_input_limit is not None:
            limits.append(self.provider_input_limit)
        return max(0, min(limits))


@dataclass(frozen=True)
class InputTokenCount:
    count: int
    method: str
    is_estimate: bool = True


class TokenCounter(Protocol):
    def count_input_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> InputTokenCount:
        ...


class Utf8ByteTokenCounter:
    """Byte-based estimate used only when a compatible tokenizer is unavailable."""

    def count_input_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> InputTokenCount:
        payload_bytes = len(system_prompt.encode("utf-8")) + len(
            user_prompt.encode("utf-8")
        )
        return InputTokenCount(
            payload_bytes + CHAT_MESSAGE_OVERHEAD_TOKENS,
            "utf8-byte-based-estimate",
        )


class HuggingFaceTokenCounter:
    def __init__(self, tokenizer: Any, model_name: str):
        self.tokenizer = tokenizer
        self.model_name = model_name

    def count_input_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> InputTokenCount:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        apply_chat_template = getattr(self.tokenizer, "apply_chat_template", None)
        if callable(apply_chat_template):
            try:
                tokens = apply_chat_template(
                    messages,
                    tokenize=True,
                    add_generation_prompt=True,
                )
            except (TypeError, ValueError) as error:
                logger.info(
                    "Tokenizer chat template unavailable for %s: %s",
                    self.model_name,
                    error,
                )
            else:
                return InputTokenCount(
                    len(tokens),
                    f"transformers-chat-template:{self.model_name}",
                    is_estimate=False,
                )
        text_tokens = self.tokenizer.encode(
            system_prompt + "\n" + user_prompt,
            add_special_tokens=True,
        )
        return InputTokenCount(
            len(text_tokens) + CHAT_MESSAGE_OVERHEAD_TOKENS,
            f"transformers-tokenizer:{self.model_name}",
            is_estimate=False,
        )


class TiktokenTokenCounter:
    def __init__(
        self,
        encoding: Any,
        model_name: str,
        method_label: str = "tiktoken-exact-model-chat-estimate",
        is_estimate: bool = True,
    ):
        self.encoding = encoding
        self.model_name = model_name
        self.method_label = method_label
        self.is_estimate = is_estimate

    def count_input_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> InputTokenCount:
        content_count = len(self.encoding.encode(system_prompt)) + len(
            self.encoding.encode(user_prompt)
        )
        return InputTokenCount(
            content_count + CHAT_MESSAGE_OVERHEAD_TOKENS,
            f"{self.method_label}:{self.model_name}",
            is_estimate=self.is_estimate,
        )


def resolve_token_counter(model_name: str | None) -> TokenCounter:
    if model_name:
        try:
            from transformers import AutoTokenizer
        except ImportError:
            pass
        else:
            try:
                tokenizer = AutoTokenizer.from_pretrained(
                    model_name,
                    local_files_only=True,
                    trust_remote_code=False,
                )
            except (OSError, ValueError, KeyError) as error:
                logger.info(
                    "No local Hugging Face tokenizer for %s: %s",
                    model_name,
                    error,
                )
            else:
                return HuggingFaceTokenCounter(tokenizer, model_name)

        if model_name.startswith(("gpt-", "o1", "o3", "o4")):
            try:
                import tiktoken
                from tiktoken.model import MODEL_TO_ENCODING
            except ImportError:
                pass
            else:
                if model_name in MODEL_TO_ENCODING:
                    try:
                        encoding = tiktoken.encoding_for_model(model_name)
                    except KeyError:
                        logger.info(
                            "No exact tiktoken encoding could be loaded for %s.",
                            model_name,
                        )
                    else:
                        return TiktokenTokenCounter(
                            encoding,
                            model_name,
                            "tiktoken-exact-model-chat-estimate",
                            is_estimate=False,
                        )
                else:
                    logger.info(
                        "No exact tiktoken model mapping for %s.",
                        model_name,
                    )

                try:
                    approximate_encoding = tiktoken.get_encoding("o200k_base")
                except (KeyError, ValueError):
                    logger.info(
                        "The o200k_base approximation is unavailable for %s.",
                        model_name,
                    )
                else:
                    return TiktokenTokenCounter(
                        approximate_encoding,
                        model_name,
                        "tiktoken-o200k_base-approximation",
                        is_estimate=True,
                    )

    logger.info(
        "A model-compatible tokenizer is unavailable for %s; using the "
        "UTF-8 byte-based estimate.",
        model_name or "unspecified model",
    )
    return Utf8ByteTokenCounter()


def enforce_prompt_budget(
    system_prompt: str,
    user_prompt: str,
    *,
    stage: StageDefinition,
    substage: SubstageDefinition,
    budget: TokenBudgetConfig,
    token_counter: TokenCounter,
    token_count: InputTokenCount | None = None,
    input_limit_override: int | None = None,
) -> InputTokenCount:
    token_count = token_count or token_counter.count_input_tokens(
        system_prompt, user_prompt
    )
    available = (
        input_limit_override
        if input_limit_override is not None
        else budget.effective_input_tokens(substage)
    )
    logger.info(
        "Workflow prompt budget stage=%s substage=%s estimated_input_tokens=%d "
        "count_method=%s reserved_output_tokens=%d safety_margin_tokens=%d "
        "context_window_tokens=%d substage_input_limit=%d "
        "effective_input_limit=%d is_estimate=%s",
        stage.id.value,
        substage.name,
        token_count.count,
        token_count.method,
        substage.max_tokens,
        budget.safety_margin_tokens,
        budget.context_window_tokens,
        substage.max_input_tokens,
        available,
        token_count.is_estimate,
    )
    if token_count.count > available:
        raise PromptBudgetExceeded(
            f"Prompt exceeds token budget for stage={stage.id.value}, "
            f"substage={substage.name}: estimated_input={token_count.count}, "
            f"effective_input_limit={available}, "
            f"substage_input_limit={substage.max_input_tokens}, "
            f"reserved_output={substage.max_tokens}, "
            f"safety_margin={budget.safety_margin_tokens}, "
            f"context_window={budget.context_window_tokens}, "
            f"count_method={token_count.method}."
        )
    return token_count


def validate_substage_budgets(
    stages: tuple[StageDefinition, ...],
    budget: TokenBudgetConfig,
) -> None:
    for stage in stages:
        for substage in stage.substages:
            if substage.max_input_tokens <= 0:
                raise ValueError(
                    f"Input token limit must be positive for "
                    f"{stage.id.value}/{substage.name}."
                )
            if substage.max_tokens <= 0:
                raise ValueError(
                    f"Output token limit must be positive for "
                    f"{stage.id.value}/{substage.name}."
                )
            effective_limit = budget.effective_input_tokens(substage)
            if effective_limit <= 0:
                raise ValueError(
                    f"No input tokens remain for {stage.id.value}/"
                    f"{substage.name} after output reservation and safety margin."
                )


def validate_context_profiles() -> None:
    expected = {
        (stage.id, SubstageName(substage.name))
        for stage in STAGES
        for substage in stage.substages
    }
    if set(CONTEXT_PROFILES) != expected or len(CONTEXT_PROFILES) != 21:
        raise ContextConstructionError(
            "Context profiles must cover exactly the 21 workflow substages."
        )
    for stage in STAGES:
        for substage in stage.substages:
            profile = CONTEXT_PROFILES[(stage.id, SubstageName(substage.name))]
            profile_dependencies = tuple(
                dependency_id
                for dependency_id, _ in profile.required_previous_fields
            )
            if profile_dependencies != stage.dependencies:
                raise ContextConstructionError(
                    f"Context profile dependencies do not match {stage.id.value}."
                )


validate_context_profiles()
