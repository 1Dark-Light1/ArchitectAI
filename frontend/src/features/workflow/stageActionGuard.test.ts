import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { makeRunDetail } from '@/test/workflowFixtures'
import { captureRunPollingBaseline } from './runPolling'
import {
  STAGE_ACTION_TIMEOUT_MS,
  isStageActionTimedOut,
  readPendingStageActions,
  stageActionStorageKey,
  useStageActionGuard,
  writePendingStageActions,
} from './stageActionGuard'

const runId = 'run-1'
const stageKey = 'TECHNOLOGY_SELECTION'
const baseline = captureRunPollingBaseline(
  makeRunDetail({ status: 'PAUSED', pause_reason: 'stage_rejected' }),
)
const watermark = { id: 'event-1', at: '2026-01-02T09:59:00Z' }

beforeEach(() => {
  window.localStorage.clear()
  vi.useRealTimers()
})

describe('persisted stage action guard', () => {
  it('claims a stage once and blocks a second edit or regenerate claim', async () => {
    const { result } = renderHook(() => useStageActionGuard(runId))

    let first: Awaited<ReturnType<typeof result.current.claim>>
    let second: Awaited<ReturnType<typeof result.current.claim>>
    let third: Awaited<ReturnType<typeof result.current.claim>>
    await act(async () => {
      first = await result.current.claim(stageKey, 'edit', baseline, watermark)
      second = await result.current.claim(stageKey, 'edit', baseline, watermark)
      third = await result.current.claim(
        stageKey,
        'regenerate',
        baseline,
        watermark,
      )
    })

    expect(first!.status).toBe('claimed')
    expect(second!.status).toBe('busy')
    expect(third!.status).toBe('busy')
    expect(result.current.pendingActions).toHaveLength(1)
    expect(result.current.pendingActions[0].kind).toBe('edit')
    expect(result.current.pendingActions[0].operationId).toBeTruthy()
  })

  it('runs two concurrent different operations through one atomic claim', async () => {
    const firstHook = renderHook(() => useStageActionGuard(runId))
    const secondHook = renderHook(() => useStageActionGuard(runId))

    let first: Awaited<ReturnType<typeof firstHook.result.current.claim>>
    let second: Awaited<ReturnType<typeof secondHook.result.current.claim>>
    await act(async () => {
      ;[first, second] = await Promise.all([
        firstHook.result.current.claim(stageKey, 'edit', baseline, watermark),
        secondHook.result.current.claim(
          stageKey,
          'regenerate',
          baseline,
          watermark,
        ),
      ])
    })

    expect([first!.status, second!.status].sort()).toEqual(['busy', 'claimed'])
    expect(Object.keys(readPendingStageActions(runId))).toEqual([stageKey])
  })

  it('restores a pending action after a reload and releases only the matching operationId', async () => {
    const first = renderHook(() => useStageActionGuard(runId))
    let operationId = ''
    await act(async () => {
      const claim = await first.result.current.claim(
        stageKey,
        'edit',
        baseline,
        watermark,
      )
      if (claim.status === 'claimed') operationId = claim.operationId
    })
    first.unmount()

    const second = renderHook(() => useStageActionGuard(runId))
    expect(second.result.current.pendingActions).toHaveLength(1)

    let wrongRelease = true
    await act(async () => {
      wrongRelease = await second.result.current.release(stageKey, 'wrong-id')
    })
    expect(wrongRelease).toBe(false)
    expect(second.result.current.pendingActions).toHaveLength(1)

    let correctRelease = false
    await act(async () => {
      correctRelease = await second.result.current.release(
        stageKey,
        operationId,
      )
    })
    expect(correctRelease).toBe(true)
    expect(second.result.current.pendingActions).toHaveLength(0)
    expect(readPendingStageActions(runId)).toEqual({})
  })

  it('does not let a stale completion callback release a newer operation', async () => {
    const { result } = renderHook(() => useStageActionGuard(runId))
    let oldOperationId = ''
    let newOperationId = ''
    await act(async () => {
      const first = await result.current.claim(
        stageKey,
        'edit',
        baseline,
        watermark,
      )
      if (first.status === 'claimed') oldOperationId = first.operationId
      await result.current.release(stageKey, oldOperationId)
      const second = await result.current.claim(
        stageKey,
        'regenerate',
        baseline,
        watermark,
      )
      if (second.status === 'claimed') newOperationId = second.operationId
    })

    let staleRelease = true
    await act(async () => {
      staleRelease = await result.current.release(stageKey, oldOperationId)
    })
    expect(staleRelease).toBe(false)
    expect(result.current.pendingActions).toHaveLength(1)
    expect(result.current.pendingActions[0].operationId).toBe(newOperationId)

    let currentRelease = false
    await act(async () => {
      currentRelease = await result.current.release(
        stageKey,
        newOperationId,
      )
    })
    expect(currentRelease).toBe(true)
  })

  it('keeps the guard locked after the safety timeout until the backend is verified', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-01-02T10:00:00Z'))
    const { result } = renderHook(() => useStageActionGuard(runId))
    await act(async () => {
      const claim = await result.current.claim(
        stageKey,
        'edit',
        baseline,
        watermark,
      )
      expect(claim.status).toBe('claimed')
    })

    vi.advanceTimersByTime(STAGE_ACTION_TIMEOUT_MS + 1)
    const action = result.current.pendingActions[0]
    expect(isStageActionTimedOut(action)).toBe(true)

    let secondClaim: Awaited<ReturnType<typeof result.current.claim>>
    await act(async () => {
      secondClaim = await result.current.claim(
        stageKey,
        'edit',
        baseline,
        watermark,
      )
    })
    expect(secondClaim!.status).toBe('busy')
    expect(result.current.pendingActions).toHaveLength(1)
  })

  it('synchronizes pending actions from another tab via the storage event', async () => {
    const { result } = renderHook(() => useStageActionGuard(runId))
    expect(result.current.pendingActions).toHaveLength(0)

    const remote = {
      [stageKey]: {
        operationId: 'remote-op',
        stageKey,
        kind: 'regenerate' as const,
        baseline,
        startedAt: Date.now(),
        expiresAt: Date.now() + STAGE_ACTION_TIMEOUT_MS,
        eventWatermarkId: watermark.id,
        eventWatermarkAt: watermark.at,
      },
    }
    expect(writePendingStageActions(runId, remote)).toBe(true)
    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: stageActionStorageKey(runId),
          newValue: window.localStorage.getItem(stageActionStorageKey(runId)),
        }),
      )
    })

    await waitFor(() => {
      expect(result.current.pendingActions).toHaveLength(1)
      expect(result.current.pendingActions[0].kind).toBe('regenerate')
    })
  })

  it('refuses to claim when Web Locks are unavailable instead of using localStorage only', async () => {
    const originalLocks = navigator.locks
    Object.defineProperty(navigator, 'locks', {
      configurable: true,
      value: undefined,
    })
    try {
      const { result } = renderHook(() => useStageActionGuard(runId))
      let claim: Awaited<ReturnType<typeof result.current.claim>>
      await act(async () => {
        claim = await result.current.claim(
          stageKey,
          'edit',
          baseline,
          watermark,
        )
      })
      expect(claim!.status).toBe('unsupported')
      expect(result.current.pendingActions).toHaveLength(0)
      expect(readPendingStageActions(runId)).toEqual({})
    } finally {
      Object.defineProperty(navigator, 'locks', {
        configurable: true,
        value: originalLocks,
      })
    }
  })

  it('fails the claim safely when localStorage cannot be written', async () => {
    const setItem = vi
      .spyOn(Storage.prototype, 'setItem')
      .mockImplementation(() => {
        throw new Error('quota exceeded')
      })
    try {
      const { result } = renderHook(() => useStageActionGuard(runId))
      let claim: Awaited<ReturnType<typeof result.current.claim>>
      await act(async () => {
        claim = await result.current.claim(
          stageKey,
          'edit',
          baseline,
          watermark,
        )
      })
      expect(claim!.status).toBe('storage_error')
      expect(result.current.pendingActions).toHaveLength(0)
      expect(readPendingStageActions(runId)).toEqual({})
    } finally {
      setItem.mockRestore()
    }
  })
})
