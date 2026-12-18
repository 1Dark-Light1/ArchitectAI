import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import { renderWithProviders } from '@/test/render'
import {
  makeRunDetail,
  makeStageDetail,
  makeStageSummary,
} from '@/test/workflowFixtures'
import {
  EditStageResultModal,
} from './EditStageResultModal'
import { formatValidationDetails } from './validationDetails'
import { useEditStageResult, useStageDetail } from './hooks'
import type { PollingBaseline } from './runPolling'
import type { StageActionClaimOutcome } from './stageActionGuard'

vi.mock('./hooks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./hooks')>()
  return {
    ...actual,
    useStageDetail: vi.fn(),
    useEditStageResult: vi.fn(),
  }
})

const mockedDetail = vi.mocked(useStageDetail)
const mockedEdit = vi.mocked(useEditStageResult)

const stage = makeStageSummary('PROJECT_ANALYSIS', {
  status: 'COMPLETED',
  approval_status: 'REJECTED',
})
const run = makeRunDetail({
  status: 'PAUSED',
  pause_reason: 'stage_rejected',
})

const baseline: PollingBaseline = {
  signature: 'before-edit',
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
  mockedDetail.mockReturnValue({
    isLoading: false,
    isError: false,
    data: makeStageDetail('PROJECT_ANALYSIS'),
  } as unknown as ReturnType<typeof useStageDetail>)
  mockedEdit.mockReturnValue({
    mutateAsync: vi.fn(),
    isPending: false,
  } as unknown as ReturnType<typeof useEditStageResult>)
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

describe('EditStageResultModal', () => {
  it('preserves the draft and shows 422 details', async () => {
    const mutateAsync = vi.fn().mockRejectedValue(
      new ApiError(422, 'validation_error', 'The payload does not match.', [
        { msg: 'Required field', loc: ['payload', 'project_overview'] },
        { type: 'value_error' },
        'raw fallback',
      ]),
    )
    mockedEdit.mockReturnValue({
      mutateAsync,
      isPending: false,
    } as unknown as ReturnType<typeof useEditStageResult>)

    const onActionQueued = vi.fn()
    const onClose = vi.fn()
    const captureBaseline = vi.fn(() => baseline)
    renderWithProviders(
      <EditStageResultModal
        run={run}
        stage={stage}
        {...actionGuardProps}
        captureBaseline={captureBaseline}
        onActionQueued={onActionQueued}
        onClose={onClose}
      />,
    )

    const editor = screen.getByLabelText('Generated result JSON')
    const originalValue = (editor as HTMLTextAreaElement).value
    await userEvent.click(screen.getByRole('button', { name: 'Review and apply' }))
    await userEvent.click(
      screen.getByRole('button', { name: 'Apply and invalidate downstream' }),
    )

    expect(await screen.findByText(/Required field/)).toBeInTheDocument()
    expect(screen.getByText(/Validation error 2/)).toBeInTheDocument()
    expect(screen.getByText(/raw fallback/)).toBeInTheDocument()
    expect((screen.getByLabelText('Generated result JSON') as HTMLTextAreaElement).value).toBe(
      originalValue,
    )
    expect(onActionQueued).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
  })

  it('captures baseline before the mutation and arms polling after acceptance', async () => {
    const mutateAsync = vi.fn().mockResolvedValue({
      run_id: run.id,
      stage_key: stage.stage_key,
      status: 'QUEUED',
      message: 'accepted',
    })
    mockedEdit.mockReturnValue({
      mutateAsync,
      isPending: false,
    } as unknown as ReturnType<typeof useEditStageResult>)

    const calls: string[] = []
    const onActionQueued = vi.fn((pollingBaseline: PollingBaseline) => {
      calls.push(`poll:${pollingBaseline.signature}`)
    })
    const onClose = vi.fn(() => calls.push('close'))
    const captureBaseline = vi.fn(() => {
      calls.push('capture')
      return baseline
    })

    renderWithProviders(
      <EditStageResultModal
        run={run}
        stage={stage}
        {...actionGuardProps}
        captureBaseline={captureBaseline}
        onActionQueued={onActionQueued}
        onClose={onClose}
      />,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Review and apply' }))
    await userEvent.click(
      screen.getByRole('button', { name: 'Apply and invalidate downstream' }),
    )

    await waitFor(() => {
      expect(onActionQueued).toHaveBeenCalledWith(baseline)
      expect(onClose).toHaveBeenCalled()
    })
    expect(captureBaseline).toHaveBeenCalledWith()
    expect(claimStageAction).toHaveBeenCalledWith(
      stage.stage_key,
      'edit',
      baseline,
      watermark,
    )
    expect(releaseStageAction).not.toHaveBeenCalled()
    expect(calls).toEqual(['capture', 'poll:before-edit', 'close'])
  })

  it.each([
    ['409', new ApiError(409, 'invalid_state', 'This stage changed.')],
    ['404', new ApiError(404, 'not_found', 'Workflow stage not found.')],
    ['500', new ApiError(500, 'internal_error', 'The server failed.')],
    ['network', new Error('Network request failed.')],
  ])('preserves the draft after a %s failure', async (label, failure) => {
    const mutateAsync = vi.fn().mockRejectedValue(failure)
    mockedEdit.mockReturnValue({
      mutateAsync,
      isPending: false,
    } as unknown as ReturnType<typeof useEditStageResult>)

    const onActionQueued = vi.fn()
    const onClose = vi.fn()
    renderWithProviders(
      <EditStageResultModal
        run={run}
        stage={stage}
        {...actionGuardProps}
        captureBaseline={() => baseline}
        onActionQueued={onActionQueued}
        onClose={onClose}
      />,
    )

    const editor = screen.getByLabelText('Generated result JSON')
    const draft = JSON.stringify(
      { project_overview: 'Draft that must survive the failure' },
      null,
      2,
    )
    const comment = screen.getByLabelText('Change comment (optional)')
    const draftComment = `draft comment for ${label}`
    fireEvent.change(editor, { target: { value: draft } })
    fireEvent.change(comment, { target: { value: draftComment } })
    await userEvent.click(screen.getByRole('button', { name: 'Review and apply' }))
    await userEvent.click(
      screen.getByRole('button', { name: 'Apply and invalidate downstream' }),
    )

    await waitFor(() => {
      expect(mutateAsync).toHaveBeenCalled()
    })
    expect((editor as HTMLTextAreaElement).value).toBe(draft)
    expect((comment as HTMLTextAreaElement).value).toBe(draftComment)
    expect(onActionQueued).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
    expect(releaseStageAction).toHaveBeenCalledWith(
      stage.stage_key,
      'operation-1',
    )
    if (label === '404') {
      expect(
        await screen.findByText(/draft stays in the editor/i),
      ).toBeInTheDocument()
      expect(
        screen.getByRole('button', { name: 'Close and discard draft' }),
      ).toBeInTheDocument()
    }
  })

  it('does not send a duplicate mutation when the stage guard rejects the claim', async () => {
    const mutateAsync = vi.fn()
    mockedEdit.mockReturnValue({
      mutateAsync,
      isPending: false,
    } as unknown as ReturnType<typeof useEditStageResult>)
    claimStageAction.mockResolvedValue({ status: 'busy' })
    const onActionQueued = vi.fn()
    renderWithProviders(
      <EditStageResultModal
        run={run}
        stage={stage}
        {...actionGuardProps}
        captureBaseline={() => baseline}
        onActionQueued={onActionQueued}
        onClose={() => undefined}
      />,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Review and apply' }))
    await userEvent.click(
      screen.getByRole('button', { name: 'Apply and invalidate downstream' }),
    )

    expect(
      await screen.findByText(/already pending for this stage/i),
    ).toBeInTheDocument()
    expect(mutateAsync).not.toHaveBeenCalled()
    expect(onActionQueued).not.toHaveBeenCalled()
    expect(releaseStageAction).not.toHaveBeenCalled()
  })

  it('does not send invalid JSON', async () => {
    const mutateAsync = vi.fn()
    mockedEdit.mockReturnValue({
      mutateAsync,
      isPending: false,
    } as unknown as ReturnType<typeof useEditStageResult>)
    renderWithProviders(
      <EditStageResultModal
        run={run}
        stage={stage}
        {...actionGuardProps}
        captureBaseline={() => baseline}
        onActionQueued={() => undefined}
        onClose={() => undefined}
      />,
    )

    const editor = screen.getByLabelText('Generated result JSON')
    fireEvent.change(editor, { target: { value: '{"broken":' } })
    await userEvent.click(screen.getByRole('button', { name: 'Review and apply' }))

    expect(await screen.findByText(/Invalid JSON/)).toBeInTheDocument()
    expect(mutateAsync).not.toHaveBeenCalled()
  })

  it('formats defensive validation details without assuming all fields exist', () => {
    expect(
      formatValidationDetails([
        { loc: ['payload', 'name'], msg: 'Required' },
        { loc: 'payload.other', msg: 'Wrong type', type: 'type_error' },
        { type: 'unknown' },
        'fallback',
      ]),
    ).toEqual([
      'payload.name: Required',
      'payload.other: Wrong type (type_error)',
      'Validation error 3: {"type":"unknown"}',
      'fallback',
    ])
    expect(formatValidationDetails('plain')).toEqual(['plain'])
    expect(formatValidationDetails(null)).toEqual([])
    expect(formatValidationDetails(42)).toEqual(['42'])
    expect(
      formatValidationDetails([null, { loc: { field: 'x' }, msg: 'No location', type: 7 }]),
    ).toEqual(['null', 'No location'])
    const objectDetails = formatValidationDetails({
      msg: 'Object-shaped details',
      loc: ['payload'],
    })
    expect(objectDetails).toHaveLength(1)
    expect(objectDetails[0]).toContain('Object-shaped details')
  })
})
