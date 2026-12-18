import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import * as runsApi from '@/api/runs'
import { renderWithProviders } from '@/test/render'
import {
  RUN_ID,
  STAGE_KEYS,
  makeRunDetail,
  makeStageSummary,
} from '@/test/workflowFixtures'
import { RunActions } from './RunActions'

vi.mock('@/api/runs', () => ({
  resumeRun: vi.fn(),
  cancelRun: vi.fn(),
}))

const mocked = vi.mocked(runsApi)

function withStages(
  overrides: Parameters<typeof makeRunDetail>[0] = {},
) {
  const stages = STAGE_KEYS.map((key) =>
    makeStageSummary(key, {
      status: 'COMPLETED',
      approval_status: 'APPROVED',
    }),
  )
  return makeRunDetail({
    approval_mode: 'MANUAL',
    status: 'NEEDS_REVIEW',
    pause_reason: 'approval_required',
    stages,
    ...overrides,
  })
}

beforeEach(() => {
  mocked.resumeRun.mockReset()
  mocked.cancelRun.mockReset()
  mocked.resumeRun.mockResolvedValue({
    run_id: 'run-1',
    status: 'NEEDS_REVIEW',
    message: 'queued',
  })
  mocked.cancelRun.mockResolvedValue({
    run_id: 'run-1',
    status: 'CANCELLED',
  })
})

describe('RunActions', () => {
  it('allows Resume after approval even when the next StageStatus is PENDING', async () => {
    const run = withStages({
      stages: STAGE_KEYS.map((key) =>
        makeStageSummary(key, {
          status: key === 'PROJECT_ANALYSIS' ? 'COMPLETED' : 'PENDING',
          approval_status:
            key === 'PROJECT_ANALYSIS' ? 'APPROVED' : 'NOT_REQUIRED',
        }),
      ),
    })
    renderWithProviders(<RunActions run={run} />)

    const resume = screen.getByRole('button', { name: 'Resume' })
    expect(resume).toBeInTheDocument()
    await userEvent.click(resume)
    await waitFor(() => {
      expect(mocked.resumeRun).toHaveBeenCalledWith(RUN_ID)
    })
  })

  it('blocks Resume while a completed stage awaits approval', () => {
    const run = withStages({
      stages: STAGE_KEYS.map((key) =>
        makeStageSummary(key, {
          status: key === 'PROJECT_ANALYSIS' ? 'COMPLETED' : 'PENDING',
          approval_status:
            key === 'PROJECT_ANALYSIS' ? 'PENDING' : 'NOT_REQUIRED',
        }),
      ),
    })
    renderWithProviders(<RunActions run={run} />)

    expect(screen.queryByRole('button', { name: 'Resume' })).not.toBeInTheDocument()
    expect(
      screen.getByText('Approve the completed stage before resuming this run.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
  })

  it('blocks Resume after a rejected stage and offers Cancel', () => {
    const run = withStages({
      status: 'PAUSED',
      pause_reason: 'stage_rejected',
      stages: STAGE_KEYS.map((key) =>
        makeStageSummary(key, {
          status: key === 'PROJECT_ANALYSIS' ? 'COMPLETED' : 'PENDING',
          approval_status:
            key === 'PROJECT_ANALYSIS' ? 'REJECTED' : 'NOT_REQUIRED',
        }),
      ),
    })
    renderWithProviders(<RunActions run={run} />)

    expect(screen.queryByRole('button', { name: 'Resume' })).not.toBeInTheDocument()
    expect(
      screen.getByText(/Edit or regenerate the stage before resuming/),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
  })

  it('locks Resume and Cancel while a background stage action is pending', () => {
    const run = withStages({ status: 'PAUSED', pause_reason: 'result_edited' })
    renderWithProviders(
      <RunActions
        run={run}
        backgroundPending
        onCheckStatus={() => undefined}
      />,
    )

    expect(screen.queryByRole('button', { name: 'Resume' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument()
    expect(
      screen.getByText(/Resume and cancel are locked/),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /Check current status/ }),
    ).toBeInTheDocument()
  })

  it('allows Resume after the final stage is approved', () => {
    const run = withStages({
      stages: STAGE_KEYS.map((key) =>
        makeStageSummary(key, { status: 'COMPLETED', approval_status: 'APPROVED' }),
      ),
    })
    renderWithProviders(<RunActions run={run} />)

    expect(screen.getByRole('button', { name: 'Resume' })).toBeInTheDocument()
  })

  it('cancels an active run after confirmation', async () => {
    const run = withStages({
      status: 'PAUSED',
      pause_reason: 'stage_rejected',
    })
    renderWithProviders(<RunActions run={run} />)

    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await userEvent.click(screen.getByRole('button', { name: 'Cancel run' }))

    await waitFor(() => {
      expect(mocked.cancelRun).toHaveBeenCalledWith(RUN_ID)
    })
  })

  it('renders no workflow actions for terminal runs', () => {
    const run = makeRunDetail({ status: 'COMPLETED' })
    renderWithProviders(<RunActions run={run} />)

    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
