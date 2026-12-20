from dataclasses import dataclass, replace
from typing import Type

from pydantic import BaseModel

from .workflow_models import (
    ApiDesignOutput,
    ArchitectureDesignOutput,
    DatabaseDesignOutput,
    DevelopmentPlanOutput,
    PreliminaryReview,
    ProjectAnalysisOutput,
    SecurityAnalysisOutput,
    StageAnalysis,
    StageId,
    TechnologySelectionOutput,
)


@dataclass(frozen=True)
class SubstageDefinition:
    name: str
    purpose: str
    output_model: Type[BaseModel]
    max_tokens: int
    max_input_tokens: int

    def __post_init__(self) -> None:
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value <= 0
            for value in (self.max_tokens, self.max_input_tokens)
        ):
            raise ValueError("Substage token limits must be positive integers.")


@dataclass(frozen=True)
class StageDefinition:
    id: StageId
    name: str
    dependencies: tuple[StageId, ...]
    substages: tuple[SubstageDefinition, ...]


ANALYSIS_PURPOSE = (
    "Analyze the original project description and only the supplied relevant "
    "previous results. Prepare structured facts, requirements, constraints, "
    "missing information, and assumptions for generation. Do not generate "
    "this stage's final deliverable."
)

VALIDATION_PURPOSE = (
    "Provide a preliminary review of the generated result. Check completeness, "
    "alignment with the original requirements, internal consistency, "
    "assumptions, and consistency with supplied previous results. Return exactly "
    "one check for each review area: completeness, requirements, "
    "internal_consistency, assumptions, and previous_stage_consistency. Check "
    "status must be clear, issue_found, or not_applicable. Finding category must "
    "be completeness, contradiction, requirement_mismatch, "
    "previous_stage_conflict, security, or other; severity must be blocking, "
    "non_blocking, or informational. Review areas and finding categories are "
    "different fields: use area=requirements for the requirements check, and "
    "category=requirement_mismatch for a finding about a requirement mismatch. "
    "When applicable, include the related source requirement IDs in "
    "related_requirement_ids; use only IDs present in the supplied source ledger. "
    "Example finding: "
    '{"category":"requirement_mismatch","severity":"non_blocking",'
    '"description":"Confirm this requirement before implementation."}. '
    "Use blocking severity only when the result is unusable or unsafe. "
    "Return findings only; do not change the result or decide whether the "
    "workflow stage is completed."
)


def _stage(
    stage_id: StageId,
    name: str,
    purpose: str,
    dependencies: tuple[StageId, ...],
    output_model: Type[BaseModel],
    *,
    analysis_input_tokens: int,
    analysis_output_tokens: int,
    generation_input_tokens: int,
    generation_output_tokens: int,
    validation_input_tokens: int,
    validation_output_tokens: int,
) -> StageDefinition:
    analysis = SubstageDefinition(
        name="analysis",
        purpose=ANALYSIS_PURPOSE,
        output_model=StageAnalysis,
        max_tokens=analysis_output_tokens,
        max_input_tokens=analysis_input_tokens,
    )
    generation = SubstageDefinition(
        name="generation",
        purpose=purpose,
        output_model=output_model,
        max_tokens=generation_output_tokens,
        max_input_tokens=generation_input_tokens,
    )
    validation = SubstageDefinition(
        name="validation",
        purpose=VALIDATION_PURPOSE,
        output_model=PreliminaryReview,
        max_tokens=validation_output_tokens,
        max_input_tokens=validation_input_tokens,
    )
    return StageDefinition(
        id=stage_id,
        name=name,
        dependencies=dependencies,
        substages=(analysis, generation, validation),
    )


STAGES = (
    _stage(
        StageId.PROJECT_ANALYSIS,
        "Project Analysis",
        (
            "Describe the project type and purpose, target users, functional and "
            "non-functional requirements, main features, technical and business "
            "constraints, external integrations, complexity, missing information, "
            "and explicit assumptions. Do not choose technologies or design "
            "architecture, databases, or APIs."
        ),
        (),
        ProjectAnalysisOutput,
        analysis_input_tokens=8000,
        analysis_output_tokens=900,
        generation_input_tokens=10000,
        generation_output_tokens=1800,
        validation_input_tokens=10000,
        validation_output_tokens=1500,
    ),
    _stage(
        StageId.TECHNOLOGY_SELECTION,
        "Technology Selection",
        (
            "Recommend a technology stack based on requirements. Compare suitable "
            "alternatives and explain advantages, disadvantages, limitations, "
            "compatibility, and project-specific rationale. Do not claim evidence "
            "from a Knowledge Base unless supplied in context; do not invent facts."
        ),
        (StageId.PROJECT_ANALYSIS,),
        TechnologySelectionOutput,
        analysis_input_tokens=10000,
        analysis_output_tokens=1000,
        generation_input_tokens=12000,
        generation_output_tokens=3200,
        validation_input_tokens=14000,
        validation_output_tokens=1800,
    ),
    _stage(
        StageId.ARCHITECTURE_DESIGN,
        "Architecture Design",
        (
            "Define the architectural style, components and responsibilities, "
            "component communication, data flows, external integrations, and "
            "scalability and maintainability considerations. Give components stable "
            "IDs and reference them in connections. Use the selected technologies."
        ),
        (StageId.PROJECT_ANALYSIS, StageId.TECHNOLOGY_SELECTION),
        ArchitectureDesignOutput,
        analysis_input_tokens=12000,
        analysis_output_tokens=1100,
        generation_input_tokens=14000,
        generation_output_tokens=2000,
        validation_input_tokens=16000,
        validation_output_tokens=2000,
    ),
    _stage(
        StageId.DATABASE_DESIGN,
        "Database Design",
        (
            "Design entities and fields with data types, keys, foreign keys, "
            "relationships, constraints, indexes, and data-integrity rules. Keep "
            "the model consistent with requirements, selected database technology, "
            "and architecture. Include only justified project data."
        ),
        (
            StageId.PROJECT_ANALYSIS,
            StageId.TECHNOLOGY_SELECTION,
            StageId.ARCHITECTURE_DESIGN,
        ),
        DatabaseDesignOutput,
        analysis_input_tokens=14000,
        analysis_output_tokens=1200,
        generation_input_tokens=16000,
        generation_output_tokens=2200,
        validation_input_tokens=18000,
        validation_output_tokens=2200,
    ),
    _stage(
        StageId.API_DESIGN,
        "API Design",
        (
            "Define API style and endpoints with HTTP methods, paths, purpose, "
            "parameters, request/response shapes, status codes, authentication, "
            "authorization, and documentation requirements. Keep it consistent "
            "with requirements, architecture, and database design. Use HTTP methods "
            "exactly from GET, POST, PUT, PATCH, DELETE, OPTIONS, or HEAD."
        ),
        (
            StageId.PROJECT_ANALYSIS,
            StageId.ARCHITECTURE_DESIGN,
            StageId.DATABASE_DESIGN,
        ),
        ApiDesignOutput,
        analysis_input_tokens=14000,
        analysis_output_tokens=1200,
        generation_input_tokens=16000,
        generation_output_tokens=2400,
        validation_input_tokens=20000,
        validation_output_tokens=2400,
    ),
    _stage(
        StageId.SECURITY_ANALYSIS,
        "Security Analysis",
        (
            "Identify confirmed risks, potential risks, and general recommendations "
            "as distinct classifications. For each risk provide severity, impact, "
            "mitigation, and related components. Cover authentication, authorization, "
            "input validation, API security, data protection, access control, and "
            "relevant monitoring without asserting unverified vulnerabilities. "
            "Use classification exactly from confirmed, potential, recommendation; "
            "use severity exactly from critical, high, medium, low, informational."
        ),
        (
            StageId.PROJECT_ANALYSIS,
            StageId.ARCHITECTURE_DESIGN,
            StageId.DATABASE_DESIGN,
            StageId.API_DESIGN,
        ),
        SecurityAnalysisOutput,
        analysis_input_tokens=16000,
        analysis_output_tokens=1300,
        generation_input_tokens=18000,
        generation_output_tokens=2200,
        validation_input_tokens=22000,
        validation_output_tokens=2600,
    ),
    _stage(
        StageId.DEVELOPMENT_PLAN,
        "Development Plan",
        (
            "Provide an ordered, dependency-aware implementation roadmap with "
            "phases, tasks, outcomes, estimates, testing strategy, tools, deployment "
            "and infrastructure requirements, and minimum/recommended hardware. "
            "State assumptions behind estimates and keep the plan consistent with "
            "all supplied earlier results."
        ),
        (
            StageId.PROJECT_ANALYSIS,
            StageId.TECHNOLOGY_SELECTION,
            StageId.ARCHITECTURE_DESIGN,
            StageId.DATABASE_DESIGN,
            StageId.API_DESIGN,
            StageId.SECURITY_ANALYSIS,
        ),
        DevelopmentPlanOutput,
        analysis_input_tokens=20000,
        analysis_output_tokens=1500,
        generation_input_tokens=22000,
        generation_output_tokens=2600,
        validation_input_tokens=26000,
        validation_output_tokens=2800,
    ),
)


# Technology Selection with Knowledge Base context needs room for the extra
# source/kb_slug fields and the cited rationale (baseline keeps its own limit).
KNOWLEDGE_GENERATION_MAX_TOKENS = 4000


def stage_for_knowledge(stage: StageDefinition, knowledge_active: bool) -> StageDefinition:
    """The stage definition to execute; unchanged unless a KB context is supplied."""
    if not knowledge_active or stage.id is not StageId.TECHNOLOGY_SELECTION:
        return stage
    substages = tuple(
        replace(item, max_tokens=max(item.max_tokens, KNOWLEDGE_GENERATION_MAX_TOKENS))
        if item.name == "generation"
        else item
        for item in stage.substages
    )
    return replace(stage, substages=substages)
