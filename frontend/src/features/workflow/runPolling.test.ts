import { describe, expect, it } from 'vitest'

import type { RunDetail, RunStatus } from '@/api/types'
import { STAGE_KEYS, makeRunDetail, makeStageSummary } from '@/test/workflowFixtures'
import {
  captureRunPollingBaseline,
  runSignature,
  shouldPollRun,
} from './runPolling'

type RunOptions = {
  approval?: 'APPROVED' | 'PENDING' | 'REJECTED' | 'NOT_REQUIRED'
  version?: number | null
  revision?: number
}

function runFor(
  status: RunStatus,
  pauseReason: string | null,
  options: RunOptions = {},
): RunDetail {
  const { approval = 'REJECTED', version = 1, revision = 1 } = options
  return makeRunDetail({
    status,
    pause_reason: pauseReason,
    stages: STAGE_KEYS.map((key, index) => {
      if (key === 'PROJECT_ANALYSIS') {
        return makeStageSummary(key, {
          status: 'COMPLETED',
          approval_status: 'APPROVED',
        })
      }
      if (key === 'TECHNOLOGY_SELECTION') {
        return makeStageSummary(key, {
          status: 'COMPLETED',
          approval_status: approval,
          execution_revision: revision,
          version,
        })
      }
      return makeStageSummary(key, {
        status: index > 1 ? 'PENDING' : 'COMPLETED',
        approval_status: 'NOT_REQUIRED',
      })
    }),
  })
}

function baseInput(
  run: RunDetail,
  options: {
    mode?: 'resume' | 'background'
    baselineSignature?: string | null
    backgroundPending?: boolean
    backgroundDeadline?: number
    pollingUntil?: number
    now?: number
  } = {},
) {
  return {
    status: run.status,
    pauseReason: run.pause_reason,
    mode: options.mode ?? 'background',
    currentSignature: runSignature(run),
    baselineSignature: options.baselineSignature ?? null,
    backgroundPending: options.backgroundPending,
    backgroundDeadline: options.backgroundDeadline,
    pollingUntil: options.pollingUntil ?? 0,
    now: options.now ?? 1_000,
  }
}

const current = 1_000
const window = current + 10_000
const afterWindow = current + 40_000

describe('resume polling', () => {
  it('continues while the run is RUNNING', () => {
    const baseline = captureRunPollingBaseline(
      runFor('NEEDS_REVIEW', 'approval_required', { approval: 'PENDING' }),
    )
    const running = runFor('RUNNING', null, { approval: 'PENDING' })
    expect(
      shouldPollRun(
        baseInput(running, {
          mode: 'resume',
          baselineSignature: baseline.signature,
          pollingUntil: window,
          now: current,
        }),
      ),
    ).toBe(true)
  })

  it('continues while the stale pre-resume paused payload is unchanged', () => {
    const stale = runFor('NEEDS_REVIEW', 'approval_required', {
      approval: 'PENDING',
    })
    const baseline = captureRunPollingBaseline(stale)
    expect(
      shouldPollRun(
        baseInput(stale, {
          mode: 'resume',
          baselineSignature: baseline.signature,
          pollingUntil: window,
          now: current,
        }),
      ),
    ).toBe(true)
  })

  it('stops when a new PAUSED payload arrives', () => {
    const baseline = captureRunPollingBaseline(
      runFor('NEEDS_REVIEW', 'approval_required', { approval: 'PENDING' }),
    )
    const rejected = runFor('PAUSED', 'stage_rejected')
    expect(
      shouldPollRun(
        baseInput(rejected, {
          mode: 'resume',
          baselineSignature: baseline.signature,
          pollingUntil: window,
          now: current,
        }),
      ),
    ).toBe(false)
  })

  it('stops when a new NEEDS_REVIEW payload arrives', () => {
    const baseline = captureRunPollingBaseline(
      runFor('NEEDS_REVIEW', 'approval_required', { approval: 'PENDING' }),
    )
    const next = runFor('NEEDS_REVIEW', 'approval_required', {
      approval: 'PENDING',
      version: 2,
      revision: 2,
    })
    expect(
      shouldPollRun(
        baseInput(next, {
          mode: 'resume',
          baselineSignature: baseline.signature,
          pollingUntil: window,
          now: current,
        }),
      ),
    ).toBe(false)
  })

  it('stops after the 30-second window if the paused payload remains stale', () => {
    const stale = runFor('NEEDS_REVIEW', 'approval_required', {
      approval: 'PENDING',
    })
    const baseline = captureRunPollingBaseline(stale)
    expect(
      shouldPollRun(
        baseInput(stale, {
          mode: 'resume',
          baselineSignature: baseline.signature,
          pollingUntil: window,
          now: afterWindow,
        }),
      ),
    ).toBe(false)
  })

  it.each(['COMPLETED', 'FAILED', 'CANCELLED'] as RunStatus[])(
    'stops immediately for terminal status %s',
    (status) => {
      const baseline = captureRunPollingBaseline(
        runFor('NEEDS_REVIEW', 'approval_required', { approval: 'PENDING' }),
      )
      const terminal = runFor(status, null)
      expect(
        shouldPollRun(
          baseInput(terminal, {
            mode: 'resume',
            baselineSignature: baseline.signature,
            pollingUntil: window,
            now: current,
          }),
        ),
      ).toBe(false)
    },
  )

  it('does not poll a paused run without an active window', () => {
    const paused = runFor('PAUSED', 'interrupted_after_restart')
    const baseline = captureRunPollingBaseline(paused)
    expect(
      shouldPollRun(
        baseInput(paused, {
          mode: 'resume',
          baselineSignature: baseline.signature,
          pollingUntil: 0,
          now: current,
        }),
      ),
    ).toBe(false)
  })

  it('polls PENDING/RUNNING even without an active window', () => {
    for (const status of ['PENDING', 'RUNNING'] as RunStatus[]) {
      const run = runFor(status, null)
      expect(
        shouldPollRun(
          baseInput(run, {
            mode: 'resume',
            pollingUntil: 0,
            now: current,
          }),
        ),
      ).toBe(true)
    }
  })
})

describe('background action polling', () => {
  it.each([
    ['PAUSED', 'stage_rejected'],
    ['PAUSED', 'result_edited'],
    ['PAUSED', 'regeneration_requested'],
    ['NEEDS_REVIEW', 'approval_required'],
    ['RUNNING', null],
    ['PENDING', null],
  ] as Array<[RunStatus, string | null]>)(
    'keeps polling %s/%s until the pending action settles or times out',
    (status, pauseReason) => {
      const run = runFor(status, pauseReason)
      expect(
        shouldPollRun(
          baseInput(run, {
            backgroundPending: true,
            backgroundDeadline: window,
            now: current,
          }),
        ),
      ).toBe(true)
    },
  )

  it('stops at the safety deadline without treating the action as complete', () => {
    const run = runFor('PAUSED', 'stage_rejected')
    expect(
      shouldPollRun(
        baseInput(run, {
          backgroundPending: true,
          backgroundDeadline: window,
          now: afterWindow,
        }),
      ),
    ).toBe(false)
  })

  it('stops immediately for terminal states even while pending', () => {
    for (const status of ['COMPLETED', 'FAILED', 'CANCELLED'] as RunStatus[]) {
      const run = runFor(status, null)
      expect(
        shouldPollRun(
          baseInput(run, {
            backgroundPending: true,
            backgroundDeadline: window,
            now: current,
          }),
        ),
      ).toBe(false)
    }
  })

  it('does not keep a stale paused payload alive after the guard is cleared', () => {
    const baseline = captureRunPollingBaseline(
      runFor('PAUSED', 'result_edited', { version: 1 }),
    )
    const completed = runFor('PAUSED', 'result_edited', {
      version: 2,
      revision: 2,
    })
    expect(
      shouldPollRun(
        baseInput(completed, {
          backgroundPending: false,
          baselineSignature: baseline.signature,
          pollingUntil: window,
          now: current,
        }),
      ),
    ).toBe(false)
  })
})
