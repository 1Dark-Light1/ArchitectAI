export type User = {
  id: string
  email: string
  first_name: string | null
  last_name: string | null
  is_active: boolean
  is_verified: boolean
  roles: string[]
  created_at: string
  last_login_at: string | null
}

export type TokenResponse = {
  access_token: string
  refresh_token?: string | null
  token_type: string
  expires_in: number
}

export type LoginPayload = {
  email: string
  password: string
}

export type RegisterPayload = {
  email: string
  password: string
  first_name?: string | null
  last_name?: string | null
}

export type ProjectStatus = 'ACTIVE' | 'ARCHIVED' | 'COMPLETED'

export type LatestRun = {
  run_id: string
  status: string
  approval_mode: string
  pause_reason: string | null
  created_at: string
  completed_at: string | null
  completed_stages: number
  total_stages: number
  current_stage: string | null
  progress_percent: number
}

export type Project = {
  id: string
  name: string
  status: string
  settings: Record<string, unknown>
  created_at: string
  updated_at: string
  deleted_at: string | null
  description_version: number | null
  description: string | null
  runs_count: number
  latest_run: LatestRun | null
}

export type ProjectCreateInput = {
  name: string
  description: string
  settings?: Record<string, unknown>
}

export type ProjectUpdateInput = {
  name?: string
  status?: ProjectStatus
  description?: string
  settings?: Record<string, unknown>
}

export type RunListItem = {
  id: string
  status: string
  approval_mode: string
  pause_reason: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
  completed_stages: number
}

export type RunTotals = {
  total: number
  completed: number
  failed: number
  cancelled: number
  active: number
  success_rate: number | null
}

export type RunSummaryItem = {
  run_id: string
  project_id: string
  project_name: string
  status: string
  pause_reason: string | null
  created_at: string
  completed_stages: number
  total_stages: number
  current_stage: string | null
}

export type ActivityItem = {
  id: string
  event_type: string
  description: string | null
  project_id: string
  project_name: string
  run_id: string
  stage_key: string | null
  created_at: string
}

export type TokenSummary = {
  input_tokens: number | null
  output_tokens: number | null
  cached_input_tokens: number | null
  estimated_input_tokens: number | null
  status: 'reported' | 'partial' | 'unknown'
}

export type CostSummary = {
  currency: string
  estimated_cost_usd: number | null
  estimated_cost_status: 'estimated' | 'partial' | 'unknown'
  actual_cost_usd: number | null
  actual_cost_status: 'unknown'
  requests_without_cost: number
}

export type UsageSummary = {
  requests: number
  fake_requests: number
  models: string[]
  token: TokenSummary
  cost: CostSummary
}

export type StatisticsRange = '7d' | '30d' | '90d' | 'all'

export type StatisticsOverview = {
  range: StatisticsRange
  project_id: string | null
  projects_total: number
  runs: RunTotals
  average_duration_seconds: number | null
  usage: UsageSummary
  providers: Record<string, number>
  active_runs: RunSummaryItem[]
  recent_runs: RunSummaryItem[]
  recent_events: ActivityItem[]
  generated_at: string
}

/* Phase 5A — read-only workflow types. */

export type RunStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'PAUSED'
  | 'NEEDS_REVIEW'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'

export type StageStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'FAILED'
  | 'INVALIDATED'
  | 'SKIPPED'

export type ApprovalStatus =
  | 'NOT_REQUIRED'
  | 'PENDING'
  | 'APPROVED'
  | 'REJECTED'

export type SubstageStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'FAILED'
  | 'SKIPPED'

export type RunUsageSummary = {
  requests: number
  input_tokens: number
  output_tokens: number
  estimated_cost_usd: number
}

export type RunStageSummary = {
  stage_key: string
  status: StageStatus
  approval_status: ApprovalStatus
  execution_revision: number
  started_at: string | null
  completed_at: string | null
  version: number | null
  substages_total: number
  substages_completed: number
  substages_failed: number
}

export type RunDetail = {
  id: string
  project_id: string
  status: RunStatus
  approval_mode: string
  retention_mode: string
  pause_reason: string | null
  error_message: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
  config: Record<string, unknown>
  stages: RunStageSummary[]
  usage: RunUsageSummary
}

export type RunStartInput = {
  approval_mode: 'AUTOMATIC' | 'MANUAL'
  description?: string
  retention_mode?: 'STANDARD' | 'EXPERIMENT'
}

export type RunAcceptedResponse = {
  run_id: string
  status: string
  operation_id?: string | null
  message: string
}

export type EditStageRequest = {
  payload: Record<string, unknown>
  comment?: string | null
}

export type StageAcceptedResponse = {
  run_id: string
  stage_key: string
  status: string
  message: string
}

export type CancelResponse = {
  run_id: string
  status: string
}

export type ApprovalResponse = {
  run_id: string
  stage_key: string
  approval_status: string
  message: string
}

export type StageAnalysis = {
  summary?: string
  relevant_requirements?: string[]
  constraints?: string[]
  missing_information?: string[]
  assumptions?: string[]
  relevant_previous_stage_ids?: string[]
}

export type StageResultContent = {
  analysis?: StageAnalysis | Record<string, unknown> | null
  generated_result?: Record<string, unknown> | null
  input_summary?: string | null
}

export type ValidationCheck = {
  area?: string
  status?: string
  details?: string | null
}

export type ValidationFinding = {
  category?: string
  severity?: string
  description?: string
  related_requirement_ids?: string[]
}

export type ValidationPayload = {
  summary?: string | null
  checks?: ValidationCheck[]
  findings?: ValidationFinding[]
  warnings?: string[]
  unresolved_warnings?: string[]
  unresolved_assumptions?: string[]
}

export type RunStageResult = {
  stage_key: string
  status: StageStatus
  approval_status: ApprovalStatus
  execution_revision: number
  version: number | null
  content: StageResultContent
  warnings: string[]
  assumptions: string[]
  validation: ValidationPayload | null
}

export type RunResults = {
  run_id: string
  status: RunStatus
  stages: RunStageResult[]
}

export type RunEvent = {
  id: string
  event_type: string
  description: string | null
  stage_key: string | null
  metadata: Record<string, unknown>
  created_at: string
}

export type RunEventList = {
  run_id: string
  total: number
  items: RunEvent[]
}

export type StageVersionInfo = {
  version: number
  author_type: string
  author_user_id: string | null
  change_reason: string | null
  created_at: string
}

export type StageSubstageInfo = {
  substage_key: string
  status: SubstageStatus
  execution_revision: number
  attempt_number: number
  started_at: string | null
  completed_at: string | null
  error_message: string | null
  has_raw_response: boolean
}

export type StageDetail = {
  stage_key: string
  status: StageStatus
  approval_status: ApprovalStatus
  approval_comment: string | null
  execution_revision: number
  version: number | null
  content: StageResultContent
  warnings: string[]
  assumptions: string[]
  validation: ValidationPayload | null
  versions: StageVersionInfo[]
  substages: StageSubstageInfo[]
}

export type SubstageAttempt = {
  substage_key: string
  execution_revision: number
  attempt_number: number
  status: SubstageStatus
  started_at: string | null
  completed_at: string | null
  duration_ms: number | null
  error_code: string | null
  error_message: string | null
  has_raw_response: boolean
  is_current_revision: boolean
  usage: UsageSummary
  raw_response: string | null
}

export type SubstageHistory = {
  run_id: string
  stage_key: string
  include_raw: boolean
  items: SubstageAttempt[]
}

export type SubstageValidationCheck = {
  area: string
  status: string
  details: string | null
}

export type SubstageValidationFinding = {
  severity: string
  finding_type: string
  message: string
  details: Record<string, unknown>
  is_resolved: boolean
  created_at: string
}

export type SubstageValidation = {
  checks: SubstageValidationCheck[]
  findings: SubstageValidationFinding[]
}

export type SubstageDetail = SubstageAttempt & {
  validation: SubstageValidation | null
}

/* Exact generated_result shapes from backend/workflow_models.py. */

export type Requirement = {
  description: string
  priority: string
  source: string
}

export type ProjectAnalysisResult = {
  project_overview: string
  project_type: string
  purpose: string
  target_users: string[]
  functional_requirements: Requirement[]
  non_functional_requirements: Requirement[]
  main_features: string[]
  technical_constraints: string[]
  business_constraints: string[]
  external_integrations: string[]
  complexity_assessment: string
  missing_information: string[]
  assumptions: string[]
}

export type TechnologyAlternative = {
  name: string
  advantages: string[]
  disadvantages: string[]
  reason_not_selected: string
}

export type TechnologyChoice = {
  category: string
  recommended: string
  description: string
  rationale: string
  advantages: string[]
  disadvantages: string[]
  limitations: string[]
  alternatives: TechnologyAlternative[]
  compatibility_notes: string[]
}

export type TechnologySelectionResult = {
  technologies: TechnologyChoice[]
  overall_justification: string
}

export type ArchitectureComponent = {
  id: string
  name: string
  responsibility: string
  technologies: string[]
}

export type ArchitectureConnection = {
  source_component_id: string
  target_component_id: string
  communication: string
  data_flow: string
}

export type ArchitectureDesignResult = {
  architectural_style: string
  components: ArchitectureComponent[]
  connections: ArchitectureConnection[]
  external_integrations: string[]
  scalability_considerations: string[]
  maintainability_considerations: string[]
}

export type DatabaseField = {
  name: string
  data_type: string
  nullable: boolean
  primary_key: boolean
  foreign_key: string | null
  constraints: string[]
}

export type DatabaseEntity = {
  name: string
  purpose: string
  fields: DatabaseField[]
}

export type DatabaseRelationship = {
  source_entity: string
  target_entity: string
  relationship_type: string
  cardinality: string
}

export type DatabaseDesignResult = {
  database_technology: string
  entities: DatabaseEntity[]
  relationships: DatabaseRelationship[]
  indexes: string[]
  data_integrity_rules: string[]
}

export type ApiEndpoint = {
  method: string
  path: string
  purpose: string
  parameters: Record<string, unknown>
  request_schema: Record<string, unknown>
  response_schema: Record<string, unknown>
  status_codes: number[]
  authentication: string
  authorization: string
}

export type ApiDesignResult = {
  style: string
  base_path: string
  endpoints: ApiEndpoint[]
  documentation_requirements: string[]
  not_applicable_reason: string | null
}

export type SecurityRisk = {
  title: string
  classification: string
  severity: string
  impact: string
  mitigation: string
  related_components: string[]
}

export type SecurityAnalysisResult = {
  assessment_summary: string
  risks: SecurityRisk[]
  authentication_recommendations: string[]
  authorization_recommendations: string[]
  data_protection_recommendations: string[]
  security_monitoring_recommendations: string[]
}

export type DevelopmentTask = {
  title: string
  description: string
  depends_on: string[]
  estimated_days: number | null
}

export type DevelopmentPhase = {
  name: string
  outcome: string
  tasks: DevelopmentTask[]
}

export type HardwareConfiguration = {
  cpu: string
  memory: string
  storage: string
  notes: string[]
}

export type DevelopmentPlanResult = {
  phases: DevelopmentPhase[]
  recommended_implementation_order: string[]
  testing_strategy: string[]
  development_tools: string[]
  deployment_requirements: string[]
  infrastructure_requirements: string[]
  minimum_hardware: HardwareConfiguration
  recommended_hardware: HardwareConfiguration
  estimates_assumptions: string[]
}

