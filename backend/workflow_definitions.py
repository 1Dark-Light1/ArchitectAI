from dataclasses import dataclass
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


@dataclass(frozen=True)
class StageDefinition:
    id: StageId
    name: str
    dependencies: tuple[StageId, ...]
    substages: tuple[SubstageDefinition, ...]


ANALYSIS_SUBSTAGE = SubstageDefinition(
    name="analysis",
    purpose=(
        "Analyze the original project description and only the supplied relevant "
        "previous results. Prepare structured facts, requirements, constraints, "
        "missing information, and assumptions for generation. Do not generate "
        "this stage's final deliverable."
    ),
    output_model=StageAnalysis,
    max_tokens=900,
)

VALIDATION_SUBSTAGE = SubstageDefinition(
    name="validation",
    purpose=(
        "Provide a preliminary review of the generated result. Check completeness, "
        "alignment with the original requirements, internal consistency, "
        "assumptions, and consistency with supplied previous results. Return exactly "
        "one check for every required review area. Report each issue as a structured "
        "finding; use blocking severity only when the result is unusable or unsafe. "
        "Return findings only; do not change the result or decide whether the "
        "workflow stage is completed."
    ),
    output_model=PreliminaryReview,
    max_tokens=900,
)


def _stage(
    stage_id: StageId,
    name: str,
    purpose: str,
    dependencies: tuple[StageId, ...],
    output_model: Type[BaseModel],
    generation_tokens: int,
) -> StageDefinition:
    generation = SubstageDefinition(
        name="generation",
        purpose=purpose,
        output_model=output_model,
        max_tokens=generation_tokens,
    )
    return StageDefinition(
        id=stage_id,
        name=name,
        dependencies=dependencies,
        substages=(ANALYSIS_SUBSTAGE, generation, VALIDATION_SUBSTAGE),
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
        1800,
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
        2200,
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
        2000,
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
        2200,
    ),
    _stage(
        StageId.API_DESIGN,
        "API Design",
        (
            "Define API style and endpoints with HTTP methods, paths, purpose, "
            "parameters, request/response shapes, status codes, authentication, "
            "authorization, and documentation requirements. Keep it consistent "
            "with requirements, architecture, and database design."
        ),
        (
            StageId.PROJECT_ANALYSIS,
            StageId.ARCHITECTURE_DESIGN,
            StageId.DATABASE_DESIGN,
        ),
        ApiDesignOutput,
        2400,
    ),
    _stage(
        StageId.SECURITY_ANALYSIS,
        "Security Analysis",
        (
            "Identify confirmed risks, potential risks, and general recommendations "
            "as distinct classifications. For each risk provide severity, impact, "
            "mitigation, and related components. Cover authentication, authorization, "
            "input validation, API security, data protection, access control, and "
            "relevant monitoring without asserting unverified vulnerabilities."
        ),
        (
            StageId.PROJECT_ANALYSIS,
            StageId.ARCHITECTURE_DESIGN,
            StageId.DATABASE_DESIGN,
            StageId.API_DESIGN,
        ),
        SecurityAnalysisOutput,
        2200,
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
        2600,
    ),
)
