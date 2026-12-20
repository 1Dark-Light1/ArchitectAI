from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


NonEmptyText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]


class StageId(str, Enum):
    PROJECT_ANALYSIS = "project_analysis"
    TECHNOLOGY_SELECTION = "technology_selection"
    ARCHITECTURE_DESIGN = "architecture_design"
    DATABASE_DESIGN = "database_design"
    API_DESIGN = "api_design"
    SECURITY_ANALYSIS = "security_analysis"
    DEVELOPMENT_PLAN = "development_plan"


class WorkflowStatus(str, Enum):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


class WorkflowRunStatus(str, Enum):
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


class ValidationOutcome(str, Enum):
    PASSED = "passed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


class FindingSeverity(str, Enum):
    BLOCKING = "blocking"
    NON_BLOCKING = "non_blocking"
    INFORMATIONAL = "informational"


class FindingCategory(str, Enum):
    COMPLETENESS = "completeness"
    CONTRADICTION = "contradiction"
    REQUIREMENT_MISMATCH = "requirement_mismatch"
    PREVIOUS_STAGE_CONFLICT = "previous_stage_conflict"
    SECURITY = "security"
    OTHER = "other"


class ReviewArea(str, Enum):
    COMPLETENESS = "completeness"
    REQUIREMENTS = "requirements"
    INTERNAL_CONSISTENCY = "internal_consistency"
    ASSUMPTIONS = "assumptions"
    PREVIOUS_STAGE_CONSISTENCY = "previous_stage_consistency"


class ReviewCheckStatus(str, Enum):
    CLEAR = "clear"
    ISSUE_FOUND = "issue_found"
    NOT_APPLICABLE = "not_applicable"


class WorkflowModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Requirement(WorkflowModel):
    description: NonEmptyText
    priority: NonEmptyText = "unspecified"
    source: NonEmptyText = "project description"


class StageAnalysis(WorkflowModel):
    summary: NonEmptyText
    relevant_requirements: list[NonEmptyText] = Field(default_factory=list)
    constraints: list[NonEmptyText] = Field(default_factory=list)
    missing_information: list[NonEmptyText] = Field(default_factory=list)
    assumptions: list[NonEmptyText] = Field(default_factory=list)
    relevant_previous_stage_ids: list[StageId] = Field(default_factory=list)


class ValidationFinding(WorkflowModel):
    category: FindingCategory
    severity: FindingSeverity
    description: NonEmptyText
    related_requirement_ids: list[NonEmptyText] = Field(default_factory=list)


class ReviewCheck(WorkflowModel):
    area: ReviewArea
    status: ReviewCheckStatus
    details: NonEmptyText | None = None

    @model_validator(mode="after")
    def issue_must_have_details(self):
        if self.status is ReviewCheckStatus.ISSUE_FOUND and not self.details:
            raise ValueError("A review check with an issue must include details.")
        return self


class PreliminaryReview(WorkflowModel):
    summary: NonEmptyText
    checks: list[ReviewCheck] = Field(min_length=5, max_length=5)
    findings: list[ValidationFinding] = Field(default_factory=list)
    unresolved_warnings: list[NonEmptyText] = Field(default_factory=list)
    unresolved_assumptions: list[NonEmptyText] = Field(default_factory=list)
    warnings: list[NonEmptyText] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_all_review_areas_once(self):
        areas = [check.area for check in self.checks]
        if set(areas) != set(ReviewArea) or len(areas) != len(set(areas)):
            raise ValueError("Validation must include each review area exactly once.")
        return self


class ProjectAnalysisOutput(WorkflowModel):
    project_overview: NonEmptyText
    project_type: NonEmptyText
    purpose: NonEmptyText
    target_users: list[NonEmptyText] = Field(default_factory=list)
    functional_requirements: list[Requirement] = Field(default_factory=list)
    non_functional_requirements: list[Requirement] = Field(default_factory=list)
    main_features: list[NonEmptyText] = Field(default_factory=list)
    technical_constraints: list[NonEmptyText] = Field(default_factory=list)
    business_constraints: list[NonEmptyText] = Field(default_factory=list)
    external_integrations: list[NonEmptyText] = Field(default_factory=list)
    complexity_assessment: NonEmptyText
    missing_information: list[NonEmptyText] = Field(default_factory=list)
    assumptions: list[NonEmptyText] = Field(default_factory=list)


class TechnologyAlternative(WorkflowModel):
    name: NonEmptyText
    advantages: list[NonEmptyText] = Field(default_factory=list)
    disadvantages: list[NonEmptyText] = Field(default_factory=list)
    reason_not_selected: str = ""


class TechnologyChoice(WorkflowModel):
    category: NonEmptyText
    recommended: NonEmptyText
    description: NonEmptyText
    rationale: NonEmptyText
    advantages: list[NonEmptyText] = Field(default_factory=list)
    disadvantages: list[NonEmptyText] = Field(default_factory=list)
    limitations: list[NonEmptyText] = Field(default_factory=list)
    alternatives: list[TechnologyAlternative] = Field(default_factory=list)
    compatibility_notes: list[NonEmptyText] = Field(default_factory=list)
    # Only set in Knowledge Base runs (hidden from the baseline prompt schema):
    # where the recommendation's facts come from, and the catalog entry if any.
    source: Literal["knowledge_base", "general_knowledge"] | None = None
    kb_slug: NonEmptyText | None = None

    @model_validator(mode="after")
    def knowledge_base_source_needs_slug(self):
        if self.source == "knowledge_base" and not self.kb_slug:
            raise ValueError("source=knowledge_base requires kb_slug.")
        if self.source != "knowledge_base" and self.kb_slug:
            raise ValueError("kb_slug is only allowed with source=knowledge_base.")
        return self


class TechnologySelectionOutput(WorkflowModel):
    technologies: list[TechnologyChoice] = Field(min_length=1)
    overall_justification: NonEmptyText


class ArchitectureComponent(WorkflowModel):
    id: NonEmptyText
    name: NonEmptyText
    responsibility: NonEmptyText
    technologies: list[NonEmptyText] = Field(default_factory=list)


class ArchitectureConnection(WorkflowModel):
    source_component_id: NonEmptyText
    target_component_id: NonEmptyText
    communication: NonEmptyText
    data_flow: NonEmptyText


class ArchitectureDesignOutput(WorkflowModel):
    architectural_style: NonEmptyText
    components: list[ArchitectureComponent] = Field(min_length=1)
    connections: list[ArchitectureConnection] = Field(default_factory=list)
    external_integrations: list[NonEmptyText] = Field(default_factory=list)
    scalability_considerations: list[NonEmptyText] = Field(default_factory=list)
    maintainability_considerations: list[NonEmptyText] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_component_connections(self):
        component_ids = [component.id for component in self.components]
        if len(component_ids) != len(set(component_ids)):
            raise ValueError("Architecture component IDs must be unique.")
        if len(component_ids) > 1 and not self.connections:
            raise ValueError(
                "Connections are required when the architecture has multiple components."
            )
        for connection in self.connections:
            if (
                connection.source_component_id not in component_ids
                or connection.target_component_id not in component_ids
            ):
                raise ValueError(
                    "Architecture connections must reference declared component IDs."
                )
        return self


class DatabaseField(WorkflowModel):
    name: NonEmptyText
    data_type: NonEmptyText
    nullable: bool = True
    primary_key: bool = False
    foreign_key: NonEmptyText | None = None
    constraints: list[NonEmptyText] = Field(default_factory=list)


class DatabaseEntity(WorkflowModel):
    name: NonEmptyText
    purpose: NonEmptyText
    fields: list[DatabaseField] = Field(min_length=1)


class DatabaseRelationship(WorkflowModel):
    source_entity: NonEmptyText
    target_entity: NonEmptyText
    relationship_type: NonEmptyText
    cardinality: NonEmptyText


class DatabaseDesignOutput(WorkflowModel):
    database_technology: NonEmptyText
    entities: list[DatabaseEntity] = Field(min_length=1)
    relationships: list[DatabaseRelationship] = Field(default_factory=list)
    indexes: list[NonEmptyText] = Field(default_factory=list)
    data_integrity_rules: list[NonEmptyText] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_entity_relationships(self):
        entity_names = [entity.name for entity in self.entities]
        if len(entity_names) != len(set(entity_names)):
            raise ValueError("Database entity names must be unique.")
        known_entities = set(entity_names)
        for relationship in self.relationships:
            if (
                relationship.source_entity not in known_entities
                or relationship.target_entity not in known_entities
            ):
                raise ValueError(
                    "Database relationships must reference declared entities."
                )
        return self


HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


class ApiEndpoint(WorkflowModel):
    method: HttpMethod
    path: NonEmptyText
    purpose: NonEmptyText
    parameters: dict[str, Any] = Field(default_factory=dict)
    request_schema: dict[str, Any] = Field(default_factory=dict)
    response_schema: dict[str, Any] = Field(default_factory=dict)
    status_codes: list[int] = Field(min_length=1)
    authentication: NonEmptyText
    authorization: NonEmptyText

    @field_validator("path")
    @classmethod
    def path_must_be_absolute(cls, value: str) -> str:
        if not value.startswith("/"):
            raise ValueError("API endpoint paths must start with '/'.")
        return value

    @field_validator("status_codes")
    @classmethod
    def status_codes_must_be_valid(cls, value: list[int]) -> list[int]:
        if any(code < 100 or code > 599 for code in value):
            raise ValueError("HTTP status codes must be between 100 and 599.")
        return value


class ApiDesignOutput(WorkflowModel):
    style: NonEmptyText
    base_path: NonEmptyText
    endpoints: list[ApiEndpoint] = Field(default_factory=list)
    documentation_requirements: list[NonEmptyText] = Field(default_factory=list)
    not_applicable_reason: NonEmptyText | None = None

    @model_validator(mode="after")
    def require_endpoints_or_explanation(self):
        if not self.endpoints and not self.not_applicable_reason:
            raise ValueError(
                "Provide at least one endpoint or explain why this project has no API."
            )
        endpoint_keys = [(endpoint.method, endpoint.path) for endpoint in self.endpoints]
        if len(endpoint_keys) != len(set(endpoint_keys)):
            raise ValueError("API method/path pairs must be unique.")
        return self


class SecurityRisk(WorkflowModel):
    title: NonEmptyText
    classification: Literal["confirmed", "potential", "recommendation"]
    severity: Literal["critical", "high", "medium", "low", "informational"]
    impact: NonEmptyText
    mitigation: NonEmptyText
    related_components: list[NonEmptyText] = Field(default_factory=list)


class SecurityAnalysisOutput(WorkflowModel):
    assessment_summary: NonEmptyText
    risks: list[SecurityRisk] = Field(default_factory=list)
    authentication_recommendations: list[NonEmptyText] = Field(default_factory=list)
    authorization_recommendations: list[NonEmptyText] = Field(default_factory=list)
    data_protection_recommendations: list[NonEmptyText] = Field(default_factory=list)
    security_monitoring_recommendations: list[NonEmptyText] = Field(default_factory=list)


class DevelopmentTask(WorkflowModel):
    title: NonEmptyText
    description: NonEmptyText
    depends_on: list[NonEmptyText] = Field(default_factory=list)
    estimated_days: float | None = Field(default=None, ge=0)


class DevelopmentPhase(WorkflowModel):
    name: NonEmptyText
    outcome: NonEmptyText
    tasks: list[DevelopmentTask] = Field(min_length=1)


class HardwareConfiguration(WorkflowModel):
    cpu: NonEmptyText
    memory: NonEmptyText
    storage: NonEmptyText
    notes: list[NonEmptyText] = Field(default_factory=list)


class DevelopmentPlanOutput(WorkflowModel):
    phases: list[DevelopmentPhase] = Field(min_length=1)
    recommended_implementation_order: list[NonEmptyText] = Field(min_length=1)
    testing_strategy: list[NonEmptyText] = Field(min_length=1)
    development_tools: list[NonEmptyText] = Field(default_factory=list)
    deployment_requirements: list[NonEmptyText] = Field(default_factory=list)
    infrastructure_requirements: list[NonEmptyText] = Field(default_factory=list)
    minimum_hardware: HardwareConfiguration
    recommended_hardware: HardwareConfiguration
    estimates_assumptions: list[NonEmptyText] = Field(default_factory=list)


StageOutput = (
    ProjectAnalysisOutput
    | TechnologySelectionOutput
    | ArchitectureDesignOutput
    | DatabaseDesignOutput
    | ApiDesignOutput
    | SecurityAnalysisOutput
    | DevelopmentPlanOutput
)

OutputT = TypeVar("OutputT", bound=WorkflowModel)


class StructuredResponseAttempt(WorkflowModel):
    attempt_number: int = Field(ge=1)
    response: str
    validation_error: NonEmptyText | None = None


class SubstageExecution(WorkflowModel):
    name: NonEmptyText
    duration_seconds: float = Field(ge=0)
    attempts: list[StructuredResponseAttempt] = Field(default_factory=list)


class ExecutionMetadata(WorkflowModel):
    provider: NonEmptyText
    substages: list[SubstageExecution] = Field(min_length=3, max_length=3)


class TokenUsageRecord(WorkflowModel):
    stage_id: StageId
    substage: NonEmptyText
    attempt_number: int = Field(ge=1)
    model_identifier: str | None = None
    request_status: Literal["succeeded", "failed", "incomplete", "budget_rejected"]
    request_sent: bool
    response_status: str | None = None
    incomplete_reason: str | None = None
    estimated_input_tokens: int | None = Field(default=None, ge=0)
    effective_input_limit: int | None = Field(default=None, ge=0)
    configured_input_limit: int | None = Field(default=None, ge=0)
    input_budget_expanded: bool = False
    token_count_method: NonEmptyText | None = None
    actual_input_tokens: int | None = Field(default=None, ge=0)
    actual_output_tokens: int | None = Field(default=None, ge=0)
    actual_total_tokens: int | None = Field(default=None, ge=0)
    actual_cached_input_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    request_duration_seconds: float | None = Field(default=None, ge=0)
    rejection_reason: str | None = None
    provider: str | None = None
    model_context_limit: int | None = Field(default=None, ge=0)
    server_context_limit: int | None = Field(default=None, ge=0)
    provider_input_limit: int | None = Field(default=None, ge=0)
    provider_output_limit: int | None = Field(default=None, ge=0)
    configured_context_limit: int | None = Field(default=None, ge=0)
    effective_context_limit: int | None = Field(default=None, ge=0)
    reserved_output_tokens: int | None = Field(default=None, ge=0)
    safety_margin_tokens: int | None = Field(default=None, ge=0)
    available_input_tokens: int | None = Field(default=None, ge=0)
    counting_status: Literal["exact", "approximate"] | None = None
    context_reduction_attempts: int = Field(default=0, ge=0)
    final_request_status: str | None = None


class TokenUsageGroup(WorkflowModel):
    stage_id: StageId
    substage: NonEmptyText | None = None
    requests_sent: int = Field(default=0, ge=0)
    successful_requests: int = Field(default=0, ge=0)
    failed_requests: int = Field(default=0, ge=0)
    incomplete_requests: int = Field(default=0, ge=0)
    rejected_before_api: int = Field(default=0, ge=0)
    usage_reports: int = Field(default=0, ge=0)
    estimated_input_tokens: int = Field(default=0, ge=0)
    actual_input_tokens: int | None = Field(default=None, ge=0)
    actual_output_tokens: int | None = Field(default=None, ge=0)
    actual_total_tokens: int | None = Field(default=None, ge=0)
    actual_cached_input_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0)


class WorkflowTokenUsage(WorkflowModel):
    requests_sent: int = Field(default=0, ge=0)
    successful_requests: int = Field(default=0, ge=0)
    failed_requests: int = Field(default=0, ge=0)
    incomplete_requests: int = Field(default=0, ge=0)
    rejected_before_api: int = Field(default=0, ge=0)
    usage_reports: int = Field(default=0, ge=0)
    estimated_input_tokens: int = Field(default=0, ge=0)
    actual_input_tokens: int | None = Field(default=None, ge=0)
    actual_output_tokens: int | None = Field(default=None, ge=0)
    actual_total_tokens: int | None = Field(default=None, ge=0)
    actual_cached_input_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    by_stage: list[TokenUsageGroup] = Field(default_factory=list)
    by_substage: list[TokenUsageGroup] = Field(default_factory=list)
    requests: list[TokenUsageRecord] = Field(default_factory=list)


class StageResult(WorkflowModel, Generic[OutputT]):
    stage_id: StageId
    stage_name: NonEmptyText
    status: WorkflowStatus
    validation_outcome: ValidationOutcome
    version: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime
    input_summary: NonEmptyText
    analysis: StageAnalysis
    generated_result: OutputT
    validation: PreliminaryReview
    assumptions: list[NonEmptyText] = Field(default_factory=list)
    warnings: list[NonEmptyText] = Field(default_factory=list)
    errors: list[NonEmptyText] = Field(default_factory=list)
    execution_metadata: ExecutionMetadata

    @model_validator(mode="after")
    def status_must_match_validation_outcome(self):
        expected_outcome = {
            WorkflowStatus.COMPLETED: ValidationOutcome.PASSED,
            WorkflowStatus.NEEDS_REVIEW: ValidationOutcome.NEEDS_REVIEW,
            WorkflowStatus.FAILED: ValidationOutcome.FAILED,
        }.get(self.status)
        if expected_outcome is not None and self.validation_outcome is not expected_outcome:
            raise ValueError("Stage status must match its validation outcome.")
        return self


class WorkflowExecutionFailure(WorkflowModel):
    stage_id: StageId
    stage_name: NonEmptyText
    substage: NonEmptyText
    description: NonEmptyText
    attempts: list[StructuredResponseAttempt] = Field(default_factory=list)


class WorkflowExecutionReport(WorkflowModel):
    status: WorkflowRunStatus
    completed_stages: list[StageResult[StageOutput]] = Field(default_factory=list)
    interrupted_stage: StageResult[StageOutput] | None = None
    failed_stage: WorkflowExecutionFailure | None = None
    validation_outcome: ValidationOutcome | None = None
    validation_findings: PreliminaryReview | None = None
    partial_analysis: StageAnalysis | None = None
    partial_generated_result: StageOutput | None = None
    token_usage: WorkflowTokenUsage = Field(default_factory=WorkflowTokenUsage)

    @model_validator(mode="after")
    def validate_report_state(self):
        completed_ids = [result.stage_id for result in self.completed_stages]
        expected_prefix = list(StageId)[: len(completed_ids)]
        if completed_ids != expected_prefix:
            raise ValueError("Completed stages must be a unique, ordered workflow prefix.")

        if self.status is WorkflowRunStatus.NEEDS_REVIEW:
            if (
                self.interrupted_stage is None
                or self.validation_outcome is not ValidationOutcome.NEEDS_REVIEW
                or self.interrupted_stage.status is not WorkflowStatus.NEEDS_REVIEW
                or self.validation_findings is None
                or len(completed_ids) >= len(StageId)
                or self.interrupted_stage.stage_id is not list(StageId)[len(completed_ids)]
            ):
                raise ValueError(
                    "A review-pending report requires an interrupted stage and findings."
                )
        if self.status is WorkflowRunStatus.FAILED:
            if self.failed_stage is None:
                raise ValueError("A failed report must identify the failed stage and substage.")
            if self.interrupted_stage is None and self.validation_outcome is not None:
                raise ValueError(
                    "Execution failures without a validation result must not set an outcome."
                )
            if (
                self.interrupted_stage is not None
                and self.validation_outcome is not ValidationOutcome.FAILED
            ):
                raise ValueError(
                    "A stage rejected by validation must have a failed outcome."
                )
            if len(completed_ids) >= len(StageId):
                raise ValueError("A failed stage cannot follow a completed workflow.")
            if self.failed_stage.stage_id is not list(StageId)[len(completed_ids)]:
                raise ValueError("The failed stage must follow the completed stage prefix.")
            if self.interrupted_stage is not None:
                if (
                    self.interrupted_stage.stage_id is not self.failed_stage.stage_id
                    or self.interrupted_stage.status is not WorkflowStatus.FAILED
                ):
                    raise ValueError("The failed stage result must match the failure record.")
        if self.status is WorkflowRunStatus.COMPLETED:
            if (
                self.validation_outcome is not ValidationOutcome.PASSED
                or len(self.completed_stages) != len(StageId)
                or self.interrupted_stage is not None
                or self.failed_stage is not None
                or any(
                    result.status is not WorkflowStatus.COMPLETED
                    or result.validation_outcome is not ValidationOutcome.PASSED
                    for result in self.completed_stages
                )
            ):
                raise ValueError(
                    "A completed workflow requires all seven stages to have passed."
                )
        return self
