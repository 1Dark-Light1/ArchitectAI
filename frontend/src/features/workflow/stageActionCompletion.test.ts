import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import type { RunEvent } from '@/api/types'
import { makeRunDetail, makeStageSummary } from '@/test/workflowFixtures'
import { captureRunPollingBaseline, runStateSignature } from './runPolling'
import {
  eventsAfterWatermark,
  invalidateStageActionResult,
  isStageActionSettled,
} from './stageActionCompletion'
import type { PendingStageAction } from './stageActionGuard'

const stageKey = 'TECHNOLOGY_SELECTION'
const baselineRun = makeRunDetail({
  status: 'PAUSED',
  pause_reason: 'stage_rejected',
  stages: [
    makeStageSummary('PROJECT_ANALYSIS', {
      status: 'COMPLETED',
      approval_status: 'APPROVED',
    }),
    makeStageSummary(stageKey, {
      status: 'COMPLETED',
      approval_status: 'REJECTED',
    }),
  ],
})
const baseline = captureRunPollingBaseline(baselineRun)

function action(
  overrides: Partial<PendingStageAction> = {},
): PendingStageAction {
  return {
    operationId: 'operation-1',
    stageKey,
    kind: 'edit',
    baseline,
    startedAt: 1_000,
    expiresAt: 100_000,
    eventWatermarkId: 'event-watermark',
    eventWatermarkAt: '2026-01-02T10:00:00Z',
    ...overrides,
  }
}

function event(
  id: string,
  eventType: string,
  createdAt: string,
  stage: string | null = stageKey,
): RunEvent {
  return {
    id,
    event_type: eventType,
    description: null,
    stage_key: stage,
    metadata: {},
    created_at: createdAt,
  }
}

function runWith(
  status: 'PAUSED' | 'NEEDS_REVIEW' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED',
  pauseReason: string | null,
) {
  return makeRunDetail({
    ...baselineRun,
    status,
    pause_reason: pauseReason,
    stages: baselineRun.stages,
  })
}

describe('stage action completion', () => {
  it('ignores events at or before the action watermark', () => {
    const pending = action()
    const events = [
      event('newer', 'RESULT_REVALIDATED', '2026-01-02T10:01:00Z'),
      event('other-stage', 'RESULT_REVALIDATED', '2026-01-02T10:01:00Z', 'API_DESIGN'),
      event('event-watermark', 'RESULT_EDITED', '2026-01-02T10:00:00Z'),
      event('old', 'RESULT_REVALIDATED', '2026-01-02T09:59:00Z'),
    ]
    expect(eventsAfterWatermark(events, pending).map((item) => item.id)).toEqual([
      'newer',
      'other-stage',
    ])
  })

  it('does not settle an AUTOMATIC edit from the run state alone', () => {
    const run = runWith('PAUSED', 'result_edited')
    const pending = action({ baseline: captureRunPollingBaseline(run) })
    expect(isStageActionSettled(pending, run, [])).toBe(false)
  })

  it('settles an AUTOMATIC edit only after a newer RESULT_REVALIDATED event', () => {
    const run = runWith('PAUSED', 'result_edited')
    const pending = action({ baseline: captureRunPollingBaseline(run) })
    const events = [
      event('complete', 'RESULT_REVALIDATED', '2026-01-02T10:02:00Z'),
      event('event-watermark', 'RESULT_EDITED', '2026-01-02T10:00:00Z'),
    ]
    expect(isStageActionSettled(pending, run, events)).toBe(true)
  })

  it('does not settle a MANUAL edit from RESULT_EDITED or changed stage metadata alone', () => {
    const run = runWith('PAUSED', 'stage_rejected')
    const pending = action({ baseline: captureRunPollingBaseline(run) })
    const events = [
      event('edited', 'RESULT_EDITED', '2026-01-02T10:01:00Z'),
      event('event-watermark', 'RESULT_EDITED', '2026-01-02T10:00:00Z'),
    ]
    expect(isStageActionSettled(pending, run, events)).toBe(false)
  })

  it('does not settle a MANUAL edit on a run-state change alone', () => {
    const pending = action()
    const run = runWith('NEEDS_REVIEW', 'approval_required')
    expect(runStateSignature(run)).not.toBe(pending.baseline.runState)
    expect(isStageActionSettled(pending, run, [])).toBe(false)
  })

  it('settles a MANUAL edit when the new review state is backed by its completion event', () => {
    const pending = action()
    const run = runWith('NEEDS_REVIEW', 'approval_required')
    const events = [
      event('complete', 'RESULT_REVALIDATED', '2026-01-02T10:01:00Z'),
      event('event-watermark', 'RESULT_EDITED', '2026-01-02T10:00:00Z'),
    ]
    expect(isStageActionSettled(pending, run, events)).toBe(true)
  })

  it('does not settle while regeneration_requested or RUNNING', () => {
    const pending = action({ kind: 'regenerate' })
    expect(
      isStageActionSettled(
        pending,
        runWith('PAUSED', 'regeneration_requested'),
        [],
      ),
    ).toBe(false)
    expect(
      isStageActionSettled(pending, runWith('RUNNING', null), []),
    ).toBe(false)
  })

  it('settles regenerate only at the next actual pause/review/terminal state', () => {
    const pending = action({ kind: 'regenerate' })
    expect(
      isStageActionSettled(
        pending,
        runWith('NEEDS_REVIEW', 'approval_required'),
        [],
      ),
    ).toBe(true)
    expect(
      isStageActionSettled(pending, runWith('COMPLETED', null), []),
    ).toBe(true)
  })

  it('settles an edit in an already terminal run from a newer RUN_FAILED event', () => {
    const failedRun = makeRunDetail({
      ...baselineRun,
      status: 'FAILED',
      pause_reason: null,
    })
    const pending = action({ baseline: captureRunPollingBaseline(failedRun) })
    const events = [
      event('failed', 'RUN_FAILED', '2026-01-02T10:01:00Z'),
      event('event-watermark', 'RESULT_EDITED', '2026-01-02T10:00:00Z'),
    ]
    expect(eventsAfterWatermark(events, pending).map((item) => item.id)).toEqual([
      'failed',
    ])
    expect(isStageActionSettled(pending, failedRun, [])).toBe(false)
    expect(isStageActionSettled(pending, failedRun, events)).toBe(true)
  })

  it('does not treat the safety timeout as completion', () => {
    const run = runWith('PAUSED', 'result_edited')
    const pending = action({
      baseline: captureRunPollingBaseline(run),
      expiresAt: 1_500,
    })
    expect(isStageActionSettled(pending, run, [])).toBe(false)
  })

  it('invalidates run, stage, results, substages, project and statistics after completion', () => {
    const queryClient = new QueryClient()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    invalidateStageActionResult(queryClient, 'run-1', 'project-1', stageKey)

    const keys = invalidate.mock.calls.map(([options]) => options?.queryKey)
    expect(keys).toContainEqual(queryKeys.run('run-1'))
    expect(keys).toContainEqual(queryKeys.runStage('run-1', stageKey))
    expect(keys).toContainEqual(queryKeys.runSubstages('run-1', stageKey))
    expect(keys).toContainEqual(queryKeys.runResults('run-1'))
    expect(keys).toContainEqual(queryKeys.projects)
    expect(keys).toContainEqual(queryKeys.project('project-1'))
    expect(keys).toContainEqual(queryKeys.projectRuns('project-1'))
    expect(keys).toContainEqual(queryKeys.statistics)
  })
})
