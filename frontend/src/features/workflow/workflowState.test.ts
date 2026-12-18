import { describe, expect, it } from 'vitest'

import type { RunDetail, RunStageSummary } from '@/api/types'
import {
  canCancelRun,
  canEditStage,
  canRegenerateStage,
  hasCompletedStageAwaitingApproval,
  isPollingRunStatus,
  resumeAvailability,
  stageCanDecide,
} from './workflowState'
import { STAGE_KEYS, makeRunDetail, makeStageSummary } from '@/test/workflowFixtures'

function runWithStages(
  stages: RunStageSummary[],
  overrides: Partial<RunDetail> = {},
): RunDetail {
  return makeRunDetail({
    approval_mode: 'MANUAL',
    status: 'NEEDS_REVIEW',
    pause_reason: 'approval_required',
    stages,
    ...overrides,
  })
}

function stagesWith(
  stageOverrides: Record<string, Partial<RunStageSummary>>,
): RunStageSummary[] {
  return STAGE_KEYS.map((key) =>
    makeStageSummary(key, {
      status: 'PENDING',
      approval_status: 'NOT_REQUIRED',
      started_at: null,
      completed_at: null,
      version: null,
      ...stageOverrides[key],
    }),
  )
}

describe('workflow action state', () => {
  it('blocks Resume only for a completed stage awaiting approval', () => {
    const stages = stagesWith({
      PROJECT_ANALYSIS: {
        status: 'COMPLETED',
        approval_status: 'PENDING',
      },
      TECHNOLOGY_SELECTION: { status: 'PENDING' },
    })

    expect(hasCompletedStageAwaitingApproval(stages)).toBe(true)
    expect(resumeAvailability(runWithStages(stages))).toEqual({
      allowed: false,
      reason: 'pending_approval',
    })
    expect(stageCanDecide(stages[0])).toBe(true)
  })

  it('does not treat a future StageStatus.PENDING as an approval blocker', () => {
    const stages = stagesWith({
      PROJECT_ANALYSIS: {
        status: 'COMPLETED',
        approval_status: 'APPROVED',
      },
      TECHNOLOGY_SELECTION: { status: 'PENDING' },
    })

    expect(hasCompletedStageAwaitingApproval(stages)).toBe(false)
    expect(resumeAvailability(runWithStages(stages))).toEqual({
      allowed: true,
      reason: null,
    })
  })

  it('allows Resume after the last stage is approved, with no next stage', () => {
    const stages = STAGE_KEYS.map((key) =>
      makeStageSummary(key, {
        status: 'COMPLETED',
        approval_status: 'APPROVED',
      }),
    )

    expect(hasCompletedStageAwaitingApproval(stages)).toBe(false)
    expect(resumeAvailability(runWithStages(stages))).toEqual({
      allowed: true,
      reason: null,
    })
  })

  it('blocks Resume when the last stage still awaits approval', () => {
    const stages = STAGE_KEYS.map((key) =>
      makeStageSummary(key, {
        status: 'COMPLETED',
        approval_status: key === 'DEVELOPMENT_PLAN' ? 'PENDING' : 'APPROVED',
      }),
    )

    expect(resumeAvailability(runWithStages(stages))).toEqual({
      allowed: false,
      reason: 'pending_approval',
    })
  })

  it('blocks Resume after a rejected stage and records the reason', () => {
    const stages = stagesWith({
      PROJECT_ANALYSIS: {
        status: 'COMPLETED',
        approval_status: 'REJECTED',
      },
    })
    expect(
      resumeAvailability(
        runWithStages(stages, {
          status: 'PAUSED',
          pause_reason: 'stage_rejected',
        }),
      ),
    ).toEqual({ allowed: false, reason: 'stage_rejected' })
  })

  it('blocks Resume for previous_stage_rejected and unknown reasons', () => {
    const stages = stagesWith({
      PROJECT_ANALYSIS: {
        status: 'COMPLETED',
        approval_status: 'REJECTED',
      },
    })
    expect(
      resumeAvailability(
        runWithStages(stages, {
          status: 'PAUSED',
          pause_reason: 'previous_stage_rejected',
        }),
      ),
    ).toEqual({ allowed: false, reason: 'previous_stage_rejected' })

    expect(
      resumeAvailability(
        runWithStages(stages, { status: 'PAUSED', pause_reason: 'future_reason' }),
      ),
    ).toEqual({ allowed: false, reason: 'unsupported_reason' })

    expect(
      resumeAvailability(
        runWithStages(stages, { status: 'PAUSED', pause_reason: null }),
      ),
    ).toEqual({ allowed: false, reason: 'unsupported_reason' })
  })

  it('allows known recoverable paused reasons', () => {
    const stages = stagesWith({})
    expect(
      resumeAvailability(
        runWithStages(stages, {
          status: 'PAUSED',
          pause_reason: 'interrupted_after_restart',
        }),
      ),
    ).toEqual({ allowed: true, reason: null })
    expect(
      resumeAvailability(
        runWithStages(stages, {
          status: 'PAUSED',
          pause_reason: 'result_edited',
        }),
      ),
    ).toEqual({ allowed: true, reason: null })
    expect(
      resumeAvailability(
        runWithStages(stages, {
          status: 'PAUSED',
          pause_reason: 'regeneration_requested',
        }),
      ),
    ).toEqual({ allowed: false, reason: 'unsupported_reason' })
  })

  it('stops polling for terminal, paused and review states', () => {
    expect(isPollingRunStatus('PENDING')).toBe(true)
    expect(isPollingRunStatus('RUNNING')).toBe(true)
    expect(isPollingRunStatus('PAUSED')).toBe(false)
    expect(isPollingRunStatus('NEEDS_REVIEW')).toBe(false)
    expect(isPollingRunStatus('COMPLETED')).toBe(false)
    expect(isPollingRunStatus('FAILED')).toBe(false)
    expect(isPollingRunStatus('CANCELLED')).toBe(false)
  })

  it('allows cancel for every active status and blocks terminal states', () => {
    for (const status of ['PENDING', 'RUNNING', 'PAUSED', 'NEEDS_REVIEW'] as const) {
      expect(canCancelRun(makeRunDetail({ status }))).toBe(true)
    }
    for (const status of ['COMPLETED', 'FAILED', 'CANCELLED'] as const) {
      expect(canCancelRun(makeRunDetail({ status }))).toBe(false)
    }
  })

  it('allows Edit only for completed stages outside active runs', () => {
    const completed = makeStageSummary('PROJECT_ANALYSIS', {
      status: 'COMPLETED',
      approval_status: 'APPROVED',
    })
    expect(canEditStage(completed, makeRunDetail({ status: 'PAUSED' }))).toBe(true)
    expect(canEditStage(completed, makeRunDetail({ status: 'RUNNING' }))).toBe(false)
    expect(
      canEditStage(makeStageSummary('PROJECT_ANALYSIS', { status: 'PENDING' }), makeRunDetail()),
    ).toBe(false)
  })

  it('allows Regenerate only for rejected/failed stages outside active runs', () => {
    const rejected = makeStageSummary('TECHNOLOGY_SELECTION', {
      status: 'COMPLETED',
      approval_status: 'REJECTED',
    })
    const failed = makeStageSummary('TECHNOLOGY_SELECTION', {
      status: 'FAILED',
      approval_status: 'REJECTED',
    })
    const approved = makeStageSummary('TECHNOLOGY_SELECTION', {
      status: 'COMPLETED',
      approval_status: 'APPROVED',
    })
    expect(canRegenerateStage(rejected, makeRunDetail({ status: 'PAUSED' }))).toBe(true)
    expect(canRegenerateStage(failed, makeRunDetail({ status: 'FAILED' }))).toBe(true)
    expect(canRegenerateStage(rejected, makeRunDetail({ status: 'RUNNING' }))).toBe(false)
    expect(canRegenerateStage(approved, makeRunDetail({ status: 'PAUSED' }))).toBe(false)
  })
})
