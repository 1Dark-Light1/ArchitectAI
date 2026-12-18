import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '@/test/render'
import {
  makeRunDetail,
  makeStageDetail,
  makeStageSummary,
} from '@/test/workflowFixtures'
import { StagePanel } from './StagePanel'
import { useStageDetail } from './hooks'
import { STAGE_ACTION_TIMEOUT_MS, type PendingStageAction } from './stageActionGuard'

vi.mock('./hooks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./hooks')>()
  return {
    ...actual,
    useStageDetail: vi.fn(),
  }
})

vi.mocked(useStageDetail).mockReturnValue({
  isLoading: false,
  isError: false,
  data: makeStageDetail('TECHNOLOGY_SELECTION'),
} as unknown as ReturnType<typeof useStageDetail>)

const stage = makeStageSummary('TECHNOLOGY_SELECTION', {
  status: 'COMPLETED',
  approval_status: 'REJECTED',
})
const run = makeRunDetail({
  status: 'PAUSED',
  pause_reason: 'stage_rejected',
  stages: [stage],
})

function pendingEdit(expiresAt: number): PendingStageAction {
  return {
    operationId: 'operation-1',
    stageKey: stage.stage_key,
    kind: 'edit',
    baseline: {
      signature: 'before-edit',
      runState: '["PAUSED","stage_rejected"]',
    },
    startedAt: Date.now(),
    expiresAt,
    eventWatermarkId: 'event-1',
    eventWatermarkAt: '2026-01-02T10:00:00Z',
  }
}

const commonProps = {
  run,
  stage,
  result: undefined,
  resultsLoading: false,
  resultsError: false,
  onRetryResults: vi.fn(),
  captureBaseline: () => ({
    signature: 'before-edit',
    runState: '["PAUSED","stage_rejected"]',
  }),
  claimStageAction: vi.fn(async () => ({
    status: 'claimed' as const,
    operationId: 'operation-1',
  })),
  releaseStageAction: vi.fn(async () => true),
  locksAvailable: true,
  ensureEventWatermark: vi.fn(async () => ({
    id: 'event-1',
    at: '2026-01-02T10:00:00Z',
  })),
  onCheckStatus: vi.fn(),
  checkingStatus: false,
  onActionQueued: vi.fn(),
}

describe('StagePanel background action guard', () => {
  it('hides all stage actions while an edit is pending', () => {
    renderWithProviders(
      <StagePanel
        {...commonProps}
        pendingAction={pendingEdit(Date.now() + STAGE_ACTION_TIMEOUT_MS)}
      />,
    )

    expect(screen.getByText('Edit in progress')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /Check current status/i }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit result' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Regenerate' })).not.toBeInTheDocument()
  })

  it('keeps actions locked with an explicit recheck after the safety timeout', () => {
    renderWithProviders(
      <StagePanel
        {...commonProps}
        pendingAction={pendingEdit(Date.now() - 1)}
      />,
    )

    expect(screen.getByText(/has not confirmed completion within 10 minutes/i)).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /Check current status/i }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit result' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Regenerate' })).not.toBeInTheDocument()
  })

  it('shows Edit and Regenerate for a rejected stage without a pending guard', () => {
    renderWithProviders(<StagePanel {...commonProps} pendingAction={undefined} />)

    expect(screen.getByRole('button', { name: 'Edit result' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Regenerate' })).toBeInTheDocument()
  })

  it('does not offer stage actions when Web Locks are unavailable', () => {
    renderWithProviders(
      <StagePanel
        {...commonProps}
        locksAvailable={false}
        pendingAction={undefined}
      />,
    )

    expect(
      screen.getByText('Safe stage actions are unavailable'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit result' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Regenerate' })).not.toBeInTheDocument()
  })
})
