import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import { renderWithProviders } from '@/test/render'
import { makeRunDetail, makeStageSummary } from '@/test/workflowFixtures'
import { RegenerateStageDialog } from './RegenerateStageDialog'
import { useRegenerateStage } from './hooks'
import type { PollingBaseline } from './runPolling'
import type { StageActionClaimOutcome } from './stageActionGuard'

vi.mock('./hooks', () => ({
  useRegenerateStage: vi.fn(),
}))

const mockedRegenerate = vi.mocked(useRegenerateStage)
const stage = makeStageSummary('TECHNOLOGY_SELECTION', {
  status: 'COMPLETED',
  approval_status: 'REJECTED',
})
const run = makeRunDetail({
  status: 'PAUSED',
  pause_reason: 'stage_rejected',
})

const baseline: PollingBaseline = {
  signature: 'before-regenerate',
  runState: '["PAUSED","stage_rejected"]',
}

const watermark = {
  id: 'event-1',
  at: '2026-01-02T09:59:00Z',
}

const claimStageAction = vi.fn(
  async (): Promise<StageActionClaimOutcome> => ({
    status: 'claimed',
    operationId: 'operation-1',
  }),
)
const releaseStageAction = vi.fn(async () => true)
const ensureEventWatermark = vi.fn(async () => watermark)

beforeEach(() => {
  mockedRegenerate.mockReset()
  mockedRegenerate.mockReturnValue({
    mutateAsync: vi.fn().mockResolvedValue({
      run_id: run.id,
      stage_key: stage.stage_key,
      status: 'QUEUED',
      message: 'accepted',
    }),
    isPending: false,
  } as unknown as ReturnType<typeof useRegenerateStage>)
  claimStageAction
    .mockReset()
    .mockResolvedValue({ status: 'claimed', operationId: 'operation-1' })
  releaseStageAction.mockReset().mockResolvedValue(true)
  ensureEventWatermark.mockReset().mockResolvedValue(watermark)
})

const actionGuardProps = {
  claimStageAction,
  releaseStageAction,
  ensureEventWatermark,
  actionPending: false,
}

describe('RegenerateStageDialog', () => {
  it('captures baseline before regeneration and arms polling after 202', async () => {
    const calls: string[] = []
    const captureBaseline = vi.fn(() => {
      calls.push('capture')
      return baseline
    })
    const onActionQueued = vi.fn((pollingBaseline: PollingBaseline) => {
      calls.push(`poll:${pollingBaseline.signature}`)
    })
    const onClose = vi.fn(() => calls.push('close'))

    renderWithProviders(
      <RegenerateStageDialog
        run={run}
        stage={stage}
        {...actionGuardProps}
        captureBaseline={captureBaseline}
        onActionQueued={onActionQueued}
        onClose={onClose}
      />,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Regenerate stage' }))

    await waitFor(() => {
      expect(mockedRegenerate().mutateAsync).toHaveBeenCalled()
      expect(onActionQueued).toHaveBeenCalledWith(baseline)
      expect(onClose).toHaveBeenCalled()
    })
    expect(captureBaseline).toHaveBeenCalledWith()
    expect(claimStageAction).toHaveBeenCalledWith(
      stage.stage_key,
      'regenerate',
      baseline,
      watermark,
    )
    expect(releaseStageAction).not.toHaveBeenCalled()
    expect(calls).toEqual(['capture', 'poll:before-regenerate', 'close'])
  })

  it('keeps the dialog open when the backend rejects the action', async () => {
    const mutateAsync = vi.fn().mockRejectedValue(
      new ApiError(409, 'invalid_state', 'Only a rejected stage can be regenerated.'),
    )
    mockedRegenerate.mockReturnValue({
      mutateAsync,
      isPending: false,
    } as unknown as ReturnType<typeof useRegenerateStage>)
    const onClose = vi.fn()

    renderWithProviders(
      <RegenerateStageDialog
        run={run}
        stage={stage}
        {...actionGuardProps}
        captureBaseline={() => baseline}
        onActionQueued={() => undefined}
        onClose={onClose}
      />,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Regenerate stage' }))

    expect(
      (await screen.findAllByText('Only a rejected stage can be regenerated.')).length,
    ).toBeGreaterThan(0)
    expect(onClose).not.toHaveBeenCalled()
    expect(releaseStageAction).toHaveBeenCalledWith(
      stage.stage_key,
      'operation-1',
    )
    expect(screen.getByRole('button', { name: 'Regenerate stage' })).toBeEnabled()
  })
})
