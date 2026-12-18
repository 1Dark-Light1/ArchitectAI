import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import * as runsApi from '@/api/runs'
import { renderWithProviders } from '@/test/render'
import { makeStageSummary } from '@/test/workflowFixtures'
import { StageDecisionDialog } from './StageDecisionDialog'

vi.mock('@/api/runs', () => ({
  approveStage: vi.fn(),
  rejectStage: vi.fn(),
}))

const mocked = vi.mocked(runsApi)

const stage = makeStageSummary('PROJECT_ANALYSIS', {
  status: 'COMPLETED',
  approval_status: 'PENDING',
})

beforeEach(() => {
  mocked.approveStage.mockReset()
  mocked.rejectStage.mockReset()
  mocked.approveStage.mockResolvedValue({
    run_id: 'run-1',
    stage_key: 'PROJECT_ANALYSIS',
    approval_status: 'APPROVED',
    message: 'approved',
  })
  mocked.rejectStage.mockResolvedValue({
    run_id: 'run-1',
    stage_key: 'PROJECT_ANALYSIS',
    approval_status: 'REJECTED',
    message: 'rejected',
  })
})

describe('StageDecisionDialog', () => {
  it('approves a stage with an optional comment', async () => {
    const onClose = vi.fn()
    renderWithProviders(
      <StageDecisionDialog
        mode="approve"
        runId="run-1"
        projectId="project-1"
        stage={stage}
        onClose={onClose}
      />,
    )

    await userEvent.type(screen.getByLabelText('Approval comment (optional)'), 'Looks good')
    await userEvent.click(screen.getByRole('button', { name: 'Approve stage' }))

    await waitFor(() => {
      expect(mocked.approveStage).toHaveBeenCalledWith(
        'run-1',
        'PROJECT_ANALYSIS',
        'Looks good',
      )
    })
    expect(onClose).toHaveBeenCalled()
  })

  it('requires a rejection comment', async () => {
    renderWithProviders(
      <StageDecisionDialog
        mode="reject"
        runId="run-1"
        projectId="project-1"
        stage={stage}
        onClose={() => undefined}
      />,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Reject stage' }))

    expect(
      screen.getByText('A rejection comment is required.'),
    ).toBeInTheDocument()
    expect(mocked.rejectStage).not.toHaveBeenCalled()
  })

  it('submits a rejection comment and displays API errors inline', async () => {
    mocked.rejectStage.mockRejectedValueOnce(
      new ApiError(409, 'invalid_state', 'This stage cannot be rejected.'),
    )
    const onClose = vi.fn()
    renderWithProviders(
      <StageDecisionDialog
        mode="reject"
        runId="run-1"
        projectId="project-1"
        stage={stage}
        onClose={onClose}
      />,
    )

    await userEvent.type(
      screen.getByLabelText('Rejection comment'),
      'Wrong stack',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Reject stage' }))

    expect(
      (await screen.findAllByText('This stage cannot be rejected.')).length,
    ).toBeGreaterThan(0)
    expect(onClose).not.toHaveBeenCalled()
    expect(mocked.rejectStage).toHaveBeenCalledWith(
      'run-1',
      'PROJECT_ANALYSIS',
      'Wrong stack',
    )
  })
})
