import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import type { StatisticsOverview } from '@/api/types'
import { getStatisticsOverview } from '@/api/statistics'
import { renderWithProviders } from '@/test/render'
import { DashboardPage } from './DashboardPage'

const authState = vi.hoisted(() => ({
  status: 'authenticated' as const,
  user: {
    id: 'user-1',
    email: 'user@example.com',
    first_name: 'E2E',
    last_name: 'Tester',
    is_active: true,
    is_verified: true,
    roles: ['USER'],
    created_at: '2026-01-01T10:00:00Z',
    last_login_at: '2026-01-02T10:00:00Z',
  },
  login: async () => {
    throw new Error('not used')
  },
  register: async () => {
    throw new Error('not used')
  },
  logout: async () => undefined,
}))

vi.mock('@/features/auth/authContext', () => ({
  useAuth: () => authState,
}))

vi.mock('@/api/statistics', () => ({
  getStatisticsOverview: vi.fn(),
}))

const mockedOverview = vi.mocked(getStatisticsOverview)

const overviewFixture: StatisticsOverview = {
  range: 'all',
  project_id: null,
  projects_total: 3,
  runs: {
    total: 4,
    completed: 2,
    failed: 1,
    cancelled: 0,
    active: 1,
    success_rate: 66.7,
  },
  average_duration_seconds: 42.5,
  usage: {
    requests: 0,
    fake_requests: 0,
    models: [],
    token: {
      input_tokens: null,
      output_tokens: null,
      cached_input_tokens: null,
      estimated_input_tokens: null,
      status: 'unknown',
    },
    cost: {
      currency: 'USD',
      estimated_cost_usd: null,
      estimated_cost_status: 'unknown',
      actual_cost_usd: null,
      actual_cost_status: 'unknown',
      requests_without_cost: 0,
    },
  },
  providers: {},
  active_runs: [
    {
      run_id: 'run-1',
      project_id: 'project-1',
      project_name: 'Student events',
      status: 'RUNNING',
      pause_reason: null,
      created_at: '2026-01-02T10:00:00Z',
      completed_stages: 2,
      total_stages: 7,
      current_stage: 'ARCHITECTURE_DESIGN',
    },
  ],
  recent_runs: [
    {
      run_id: 'run-2',
      project_id: 'project-2',
      project_name: 'Online store',
      status: 'COMPLETED',
      pause_reason: null,
      created_at: '2026-01-02T09:00:00Z',
      completed_stages: 7,
      total_stages: 7,
      current_stage: null,
    },
  ],
  recent_events: [
    {
      id: 'event-1',
      event_type: 'RUN_COMPLETED',
      description: null,
      project_id: 'project-2',
      project_name: 'Online store',
      run_id: 'run-2',
      stage_key: 'DEVELOPMENT_PLAN',
      created_at: '2026-01-02T09:30:00Z',
    },
  ],
  generated_at: '2026-01-02T10:00:00Z',
}

beforeEach(() => {
  mockedOverview.mockReset()
})

describe('DashboardPage', () => {
  it('renders KPIs, active runs and recent activity from the API', async () => {
    mockedOverview.mockResolvedValue(overviewFixture)
    renderWithProviders(<DashboardPage />)

    expect(await screen.findByLabelText('Projects: 3')).toBeInTheDocument()
    expect(screen.getByLabelText('Workflow runs: 4')).toBeInTheDocument()
    expect(screen.getByLabelText('Active runs: 1')).toBeInTheDocument()
    expect(screen.getByLabelText('Success rate: 66.7%')).toBeInTheDocument()
    expect(screen.getAllByText('Student events').length).toBeGreaterThan(0)
    expect(screen.getByText('Architecture design')).toBeInTheDocument()
    expect(screen.getByText('2 of 7 stages')).toBeInTheDocument()
    expect(screen.getByText('Run completed')).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: 'Continue work' }),
    ).toHaveAttribute('href', '/projects/project-1')
  })

  it('shows the empty state for a new workspace', async () => {
    mockedOverview.mockResolvedValue({
      ...overviewFixture,
      projects_total: 0,
      runs: {
        total: 0,
        completed: 0,
        failed: 0,
        cancelled: 0,
        active: 0,
        success_rate: null,
      },
      active_runs: [],
      recent_runs: [],
      recent_events: [],
    })
    renderWithProviders(<DashboardPage />)

    expect(
      await screen.findByText('Create your first project'),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Projects: 0')).toBeInTheDocument()
    expect(screen.getByLabelText('Success rate: —')).toBeInTheDocument()
  })

  it('shows an error state with retry', async () => {
    mockedOverview.mockRejectedValueOnce(
      new ApiError(500, 'internal_error', 'Statistics unavailable.'),
    )
    renderWithProviders(<DashboardPage />)

    expect(
      await screen.findByText('Could not load dashboard'),
    ).toBeInTheDocument()
    const retry = screen.getByRole('button', { name: 'Retry' })
    mockedOverview.mockResolvedValueOnce(overviewFixture)
    await userEvent.click(retry)
    expect(await screen.findByLabelText('Projects: 3')).toBeInTheDocument()
  })
})
