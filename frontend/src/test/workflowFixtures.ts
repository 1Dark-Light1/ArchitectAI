import type {
  RunDetail,
  RunEventList,
  RunResults,
  RunStageResult,
  RunStageSummary,
  StageDetail,
  StageResultContent,
  SubstageDetail,
  SubstageHistory,
  ValidationPayload,
} from '@/api/types'

export const STAGE_KEYS = [
  'PROJECT_ANALYSIS',
  'TECHNOLOGY_SELECTION',
  'ARCHITECTURE_DESIGN',
  'DATABASE_DESIGN',
  'API_DESIGN',
  'SECURITY_ANALYSIS',
  'DEVELOPMENT_PLAN',
] as const

export const RUN_ID = 'run-11111111-1111-1111-1111-111111111111'
export const PROJECT_ID = 'project-11111111-1111-1111-1111-111111111111'

const validation: ValidationPayload = {
  summary: 'The result passes the preliminary review.',
  checks: [
    { area: 'completeness', status: 'clear', details: null },
    { area: 'requirements', status: 'clear', details: null },
  ],
  findings: [],
  warnings: ['A provider warning.'],
  unresolved_warnings: [],
  unresolved_assumptions: ['The project has a single tenant.'],
}

const generated: Record<(typeof STAGE_KEYS)[number], Record<string, unknown>> = {
  PROJECT_ANALYSIS: {
    project_overview: 'A student event platform.',
    project_type: 'Web application',
    purpose: 'Help students discover events.',
    target_users: ['Students'],
    functional_requirements: [
      {
        description: 'Browse events',
        priority: 'must',
        source: 'project description',
      },
    ],
    non_functional_requirements: [
      {
        description: 'Respond quickly',
        priority: 'should',
        source: 'project description',
      },
    ],
    main_features: ['Event listing'],
    technical_constraints: ['Web browser'],
    business_constraints: ['Limited budget'],
    external_integrations: ['Email'],
    complexity_assessment: 'Moderate.',
    missing_information: ['Launch date'],
    assumptions: ['One organizer'],
  },
  TECHNOLOGY_SELECTION: {
    technologies: [
      {
        category: 'Frontend',
        recommended: 'React',
        description: 'Component-based UI library.',
        rationale: 'Strong ecosystem.',
        advantages: ['Maintainable'],
        disadvantages: ['Tooling complexity'],
        limitations: ['Requires JavaScript'],
        alternatives: [
          {
            name: 'Vue',
            advantages: ['Simple'],
            disadvantages: ['Smaller ecosystem'],
            reason_not_selected: 'React fits the team experience.',
          },
        ],
        compatibility_notes: ['Works with Vite'],
      },
    ],
    overall_justification: 'The selected stack is cohesive.',
  },
  ARCHITECTURE_DESIGN: {
    architectural_style: 'Layered monolith.',
    components: [
      {
        id: 'web',
        name: 'Web client',
        responsibility: 'Render the user interface.',
        technologies: ['React'],
      },
    ],
    connections: [
      {
        source_component_id: 'web',
        target_component_id: 'web',
        communication: 'HTTPS',
        data_flow: 'Requests',
      },
    ],
    external_integrations: ['Email provider'],
    scalability_considerations: ['Stateless web tier'],
    maintainability_considerations: ['Clear module boundaries'],
  },
  DATABASE_DESIGN: {
    database_technology: 'PostgreSQL',
    entities: [
      {
        name: 'events',
        purpose: 'Store event records.',
        fields: [
          {
            name: 'id',
            data_type: 'uuid',
            nullable: false,
            primary_key: true,
            foreign_key: null,
            constraints: ['unique'],
          },
        ],
      },
    ],
    relationships: [
      {
        source_entity: 'events',
        target_entity: 'events',
        relationship_type: 'self',
        cardinality: '1:1',
      },
    ],
    indexes: ['events (date)'],
    data_integrity_rules: ['Every event has a title.'],
  },
  API_DESIGN: {
    style: 'REST',
    base_path: '/api/v1',
    endpoints: [
      {
        method: 'GET',
        path: '/events',
        purpose: 'List events.',
        parameters: {},
        request_schema: {},
        response_schema: { type: 'array' },
        status_codes: [200],
        authentication: 'Bearer token',
        authorization: 'Any active user',
      },
    ],
    documentation_requirements: ['OpenAPI'],
    not_applicable_reason: null,
  },
  SECURITY_ANALYSIS: {
    assessment_summary: 'No critical risks were confirmed.',
    risks: [
      {
        title: 'Session fixation',
        classification: 'potential',
        severity: 'medium',
        impact: 'Session hijacking.',
        mitigation: 'Rotate session identifiers.',
        related_components: ['web'],
      },
    ],
    authentication_recommendations: ['Use MFA'],
    authorization_recommendations: ['Check ownership'],
    data_protection_recommendations: ['Encrypt secrets'],
    security_monitoring_recommendations: ['Alert on failed logins'],
  },
  DEVELOPMENT_PLAN: {
    phases: [
      {
        name: 'Foundation',
        outcome: 'Project skeleton',
        tasks: [
          {
            title: 'Set up the repository',
            description: 'Create the initial structure.',
            depends_on: [],
            estimated_days: 1,
          },
        ],
      },
    ],
    recommended_implementation_order: ['Foundation'],
    testing_strategy: ['Unit tests'],
    development_tools: ['Vitest'],
    deployment_requirements: ['HTTPS'],
    infrastructure_requirements: ['Single host'],
    minimum_hardware: {
      cpu: '2 cores',
      memory: '4 GB',
      storage: '20 GB',
      notes: [],
    },
    recommended_hardware: {
      cpu: '4 cores',
      memory: '8 GB',
      storage: '50 GB',
      notes: ['Room to grow'],
    },
    estimates_assumptions: ['The team is familiar with React.'],
  },
}

export function stageContent(
  stageKey: string,
  options: { empty?: boolean } = {},
): StageResultContent {
  if (options.empty) return {}
  return {
    analysis: {
      summary: 'Analysis summary for this stage.',
      relevant_requirements: ['Browse events'],
      constraints: ['Web browser'],
      missing_information: [],
      assumptions: [],
      relevant_previous_stage_ids: [],
    },
    generated_result: generated[stageKey as (typeof STAGE_KEYS)[number]],
    input_summary: 'Project description and previous stage context.',
  }
}

export function makeStageResults(): RunStageResult[] {
  return STAGE_KEYS.map((stageKey) => ({
    stage_key: stageKey,
    status: 'COMPLETED',
    approval_status: 'NOT_REQUIRED',
    execution_revision: 1,
    version: 1,
    content: stageContent(stageKey),
    warnings: ['A provider warning.'],
    assumptions: ['An assumption.'],
    validation,
  }))
}

export function makeStageSummary(
  stageKey: string,
  overrides: Partial<RunStageSummary> = {},
): RunStageSummary {
  return {
    stage_key: stageKey,
    status: 'COMPLETED',
    approval_status: 'NOT_REQUIRED',
    execution_revision: 1,
    started_at: '2026-01-02T10:00:00Z',
    completed_at: '2026-01-02T10:01:00Z',
    version: 1,
    substages_total: 3,
    substages_completed: 3,
    substages_failed: 0,
    ...overrides,
  }
}

export function makeRunDetail(overrides: Partial<RunDetail> = {}): RunDetail {
  const stages: RunStageSummary[] = STAGE_KEYS.map((stageKey) =>
    makeStageSummary(stageKey),
  )

  return {
    id: RUN_ID,
    project_id: PROJECT_ID,
    status: 'COMPLETED',
    approval_mode: 'AUTOMATIC',
    retention_mode: 'STANDARD',
    knowledge_mode: 'baseline',
    pause_reason: null,
    error_message: null,
    created_at: '2026-01-02T09:59:00Z',
    started_at: '2026-01-02T10:00:00Z',
    completed_at: '2026-01-02T10:10:00Z',
    config: {
      provider: 'fake',
      model: 'fake-model',
      approval_mode: 'AUTOMATIC',
      retention_mode: 'STANDARD',
    },
    stages,
    usage: {
      requests: 21,
      input_tokens: 1200,
      output_tokens: 450,
      estimated_cost_usd: 0,
    },
    ...overrides,
  }
}

export function makeRunResults(): RunResults {
  return {
    run_id: RUN_ID,
    status: 'COMPLETED',
    stages: makeStageResults(),
  }
}

export function makeStageDetail(stageKey = 'PROJECT_ANALYSIS'): StageDetail {
  const content = stageContent(stageKey)
  return {
    stage_key: stageKey,
    status: 'COMPLETED',
    approval_status: 'NOT_REQUIRED',
    approval_comment: null,
    execution_revision: 1,
    version: 1,
    content,
    warnings: content.generated_result ? ['A provider warning.'] : [],
    assumptions: ['An assumption.'],
    validation,
    versions: [
      {
        version: 1,
        author_type: 'LLM',
        author_user_id: null,
        change_reason: null,
        created_at: '2026-01-02T10:01:00Z',
      },
    ],
    substages: [
      {
        substage_key: 'ANALYSIS',
        status: 'COMPLETED',
        execution_revision: 1,
        attempt_number: 1,
        started_at: '2026-01-02T10:00:00Z',
        completed_at: '2026-01-02T10:00:10Z',
        error_message: null,
        has_raw_response: true,
      },
    ],
  }
}

export function makeSubstageHistory(): SubstageHistory {
  return {
    run_id: RUN_ID,
    stage_key: 'PROJECT_ANALYSIS',
    include_raw: false,
    items: [
      {
        substage_key: 'ANALYSIS',
        execution_revision: 1,
        attempt_number: 1,
        status: 'COMPLETED',
        started_at: '2026-01-02T10:00:00Z',
        completed_at: '2026-01-02T10:00:10Z',
        duration_ms: 10000,
        error_code: null,
        error_message: null,
        has_raw_response: true,
        is_current_revision: true,
        usage: {
          requests: 1,
          fake_requests: 1,
          models: ['fake-model'],
          token: {
            input_tokens: 100,
            output_tokens: 50,
            cached_input_tokens: null,
            estimated_input_tokens: null,
            status: 'reported',
          },
          cost: {
            currency: 'USD',
            estimated_cost_usd: 0,
            estimated_cost_status: 'unknown',
            actual_cost_usd: null,
            actual_cost_status: 'unknown',
            requests_without_cost: 0,
          },
        },
        raw_response: null,
      },
    ],
  }
}

export function makeSubstageDetail(): SubstageDetail {
  const history = makeSubstageHistory()
  return {
    ...history.items[0],
    raw_response: '{"analysis":"raw model text"}',
    validation: {
      checks: [
        { area: 'COMPLETENESS', status: 'CLEAR', details: null },
      ],
      findings: [],
    },
  }
}

export function makeEventList(): RunEventList {
  return {
    run_id: RUN_ID,
    total: 1,
    items: [
      {
        id: 'event-1',
        event_type: 'RUN_COMPLETED',
        description: 'Workflow completed.',
        stage_key: 'DEVELOPMENT_PLAN',
        metadata: { completed_stages: 7 },
        created_at: '2026-01-02T10:10:00Z',
      },
    ],
  }
}
