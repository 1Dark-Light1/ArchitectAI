import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import * as projectsApi from '@/api/projects'
import * as runsApi from '@/api/runs'
import { renderWithProviders } from '@/test/render'
import {
  PROJECT_ID,
  RUN_ID,
  STAGE_KEYS,
  makeEventList,
  makeRunDetail,
  makeRunResults,
  makeStageDetail,
  makeStageSummary,
  makeSubstageDetail,
  makeSubstageHistory,
} from '@/test/workflowFixtures'
import { WorkflowRunPage } from './WorkflowRunPage'
import {
  STAGE_ACTION_TIMEOUT_MS,
  writePendingStageActions,
} from './stageActionGuard'

vi.mock('@/api/runs', () => ({
  getRun: vi.fn(),
  getRunResults: vi.fn(),
  getRunEvents: vi.fn(),
  getStage: vi.fn(),
  listSubstages: vi.fn(),
  getSubstage: vi.fn(),
}))

vi.mock('@/api/projects', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/projects')>()
  return {
    ...actual,
    getProject: vi.fn(),
  }
})

const mocked = vi.mocked(runsApi)
const mockedProjects = vi.mocked(projectsApi)

function renderRun() {
  return renderWithProviders(
    <Routes>
      <Route path="/workflow/:runId" element={<WorkflowRunPage />} />
    </Routes>,
    { route: `/workflow/${RUN_ID}` },
  )
}

beforeEach(() => {
  window.localStorage.clear()
  for (const fn of Object.values(mocked)) {
    fn.mockReset()
  }
  mockedProjects.getProject.mockReset()
  mockedProjects.getProject.mockResolvedValue({
    id: PROJECT_ID,
    name: 'Student events',
    status: 'ACTIVE',
    settings: {},
    created_at: '2026-01-01T10:00:00Z',
    updated_at: '2026-01-02T10:00:00Z',
    deleted_at: null,
    description_version: 1,
    description: 'Student event platform.',
    runs_count: 1,
    latest_run: null,
  })
  mocked.getRun.mockResolvedValue(makeRunDetail())
  mocked.getRunResults.mockResolvedValue(makeRunResults())
  mocked.getRunEvents.mockResolvedValue(makeEventList())
  mocked.getStage.mockResolvedValue(makeStageDetail())
  mocked.listSubstages.mockResolvedValue(makeSubstageHistory())
  mocked.getSubstage.mockResolvedValue(makeSubstageDetail())
})

describe('WorkflowRunPage', () => {
  it('renders a completed run with an edit action but no run controls', async () => {
    renderRun()

    expect(await screen.findByText('Student events')).toBeInTheDocument()
    expect(screen.getByText('Stage timeline')).toBeInTheDocument()
    expect(screen.getByText('Project overview')).toBeInTheDocument()
    expect(screen.getByText('A student event platform.')).toBeInTheDocument()
    expect(screen.getByText('Run completed')).toBeInTheDocument()
    expect(screen.getByText('Requests')).toBeInTheDocument()
    expect(screen.getByText('21')).toBeInTheDocument()

    expect(screen.getByRole('button', { name: 'Edit result' })).toBeInTheDocument()
    expect(
      screen.queryByRole('button', {
        name: /^start run$|^approve$|^reject$|^resume$|^cancel$|^regenerate$/i,
      }),
    ).not.toBeInTheDocument()
  })

  it('shows validation, attempts and version metadata without workflow controls', async () => {
    renderRun()

    await screen.findByText('Project overview')

    await userEvent.click(screen.getByRole('tab', { name: /Validation/ }))
    expect(
      screen.getByText('The result passes the preliminary review.'),
    ).toBeInTheDocument()

    await userEvent.click(screen.getByRole('tab', { name: /Attempts/ }))
    expect(await screen.findByRole('button', { name: 'View attempt' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'View attempt' }))
    expect(screen.getByText('Analysis attempt')).toBeInTheDocument()
    expect(screen.getByText('Raw model response')).toBeInTheDocument()

    await userEvent.keyboard('{Escape}')
    await userEvent.click(screen.getByRole('tab', { name: /Versions/ }))
    expect(screen.getByText('Version 1')).toBeInTheDocument()
    expect(screen.getByText('LLM')).toBeInTheDocument()
  })

  it('shows a not-found state for a missing run', async () => {
    mocked.getRun.mockRejectedValue(
      new ApiError(404, 'not_found', 'Run not found.'),
    )

    renderRun()

    expect(await screen.findByText('Workflow run not found')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to workflows' })).toHaveAttribute(
      'href',
      '/workflow',
    )
  })

  it('restores a persisted pending action after reload and keeps the stage locked', async () => {
    const stages = STAGE_KEYS.map((key) =>
      makeStageSummary(key, {
        status: key === 'PROJECT_ANALYSIS' ? 'COMPLETED' : 'PENDING',
        approval_status:
          key === 'PROJECT_ANALYSIS' ? 'REJECTED' : 'NOT_REQUIRED',
        version: key === 'PROJECT_ANALYSIS' ? 1 : null,
      }),
    )
    mocked.getRun.mockResolvedValue(
      makeRunDetail({
        status: 'PAUSED',
        pause_reason: 'stage_rejected',
        stages,
      }),
    )

    writePendingStageActions(RUN_ID, {
      PROJECT_ANALYSIS: {
        operationId: 'operation-1',
        stageKey: 'PROJECT_ANALYSIS',
        kind: 'edit',
        baseline: {
          signature: 'before-edit',
          runState: '["PAUSED","stage_rejected"]',
        },
        startedAt: Date.now(),
        expiresAt: Date.now() + STAGE_ACTION_TIMEOUT_MS,
        eventWatermarkId: 'missing-event',
        eventWatermarkAt: '2099-01-01T00:00:00Z',
      },
    })

    renderRun()

    expect(await screen.findByText('Edit in progress')).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: 'Edit result' }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: 'Regenerate' }),
    ).not.toBeInTheDocument()
    expect(
      screen.getByText(/Resume and cancel are locked/),
    ).toBeInTheDocument()
    expect(
      screen.getAllByRole('button', { name: /Check current status/ }).length,
    ).toBeGreaterThan(0)
  })

  it('shows a generic error state and retries the run query', async () => {
    mocked.getRun.mockRejectedValueOnce(
      new ApiError(500, 'internal_error', 'Workflow unavailable.'),
    )

    renderRun()

    expect(
      await screen.findByText('Could not load workflow run'),
    ).toBeInTheDocument()
    mocked.getRun.mockResolvedValueOnce(makeRunDetail())
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Student events')).toBeInTheDocument()
  })
})
