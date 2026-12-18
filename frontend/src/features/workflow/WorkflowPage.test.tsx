import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import type { StatisticsOverview } from '@/api/types'
import { getStatisticsOverview } from '@/api/statistics'
import { renderWithProviders } from '@/test/render'
import { WorkflowPage } from './WorkflowPage'

vi.mock('@/api/statistics', () => ({
  getStatisticsOverview: vi.fn(),
}))

const mockedOverview = vi.mocked(getStatisticsOverview)

const fixture: StatisticsOverview = {
  range: 'all',
  project_id: null,
  projects_total: 1,
  runs: {
    total: 2,
    completed: 1,
    failed: 0,
    cancelled: 0,
    active: 1,
    success_rate: 100,
  },
  average_duration_seconds: 60,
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
      run_id: 'run-active',
      project_id: 'project-1',
      project_name: 'Active project',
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
      run_id: 'run-recent',
      project_id: 'project-1',
      project_name: 'Completed project',
      status: 'COMPLETED',
      pause_reason: null,
      created_at: '2026-01-02T09:00:00Z',
      completed_stages: 7,
      total_stages: 7,
      current_stage: null,
    },
  ],
  recent_events: [],
  generated_at: '2026-01-02T10:00:00Z',
}

beforeEach(() => {
  mockedOverview.mockReset()
})

describe('WorkflowPage', () => {
  it('renders active and recent runs with links to run detail', async () => {
    mockedOverview.mockResolvedValue(fixture)
    renderWithProviders(<WorkflowPage />, { route: '/workflow' })

    expect(await screen.findByText('Active project')).toBeInTheDocument()
    expect(screen.getByText('Completed project')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Active project/ })).toHaveAttribute(
      'href',
      '/workflow/run-active',
    )
    expect(screen.getByRole('link', { name: /Completed project/ })).toHaveAttribute(
      'href',
      '/workflow/run-recent',
    )
    expect(screen.getByRole('button', { name: 'Start run' })).toBeInTheDocument()
    expect(screen.queryByText(/Approve/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Resume/i)).not.toBeInTheDocument()
  })

  it('shows an empty state when there are no runs', async () => {
    mockedOverview.mockResolvedValue({
      ...fixture,
      projects_total: 0,
      runs: {
        ...fixture.runs,
        total: 0,
        completed: 0,
        active: 0,
        success_rate: null,
      },
      active_runs: [],
      recent_runs: [],
    })
    renderWithProviders(<WorkflowPage />, { route: '/workflow' })

    expect(await screen.findByText('No workflow runs yet')).toBeInTheDocument()
    const browse = screen.getAllByRole('link', { name: 'Browse projects' })
    expect(browse.length).toBeGreaterThan(0)
    for (const link of browse) {
      expect(link).toHaveAttribute('href', '/projects')
    }
  })

  it('shows an error state and retries', async () => {
    mockedOverview.mockRejectedValueOnce(
      new ApiError(500, 'internal_error', 'Workflow statistics unavailable.'),
    )
    renderWithProviders(<WorkflowPage />, { route: '/workflow' })

    expect(await screen.findByText('Could not load workflows')).toBeInTheDocument()
    mockedOverview.mockResolvedValueOnce(fixture)
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Active project')).toBeInTheDocument()
  })
})
