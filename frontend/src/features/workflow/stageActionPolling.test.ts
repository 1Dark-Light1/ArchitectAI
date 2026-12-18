import { describe, expect, it, vi } from 'vitest'

import { executeStageActionWithPolling } from './stageActionPolling'

const baseline = {
  signature: 'before-action',
  runState: '["PAUSED","stage_rejected"]',
}

describe('stage action polling order', () => {
  it.each(['edit', 'regenerate'])(
    'captures baseline, performs %s, then arms polling before invalidation',
    async (actionName) => {
      const calls: string[] = []
      const result = await executeStageActionWithPolling({
        captureBaseline: () => {
          calls.push('capture-baseline')
          return baseline
        },
        action: async () => {
          calls.push(`action:${actionName}`)
          return 'accepted'
        },
        startPolling: (captured) => {
          calls.push(`start-polling:${captured.signature}`)
        },
        onSuccess: (value) => {
          calls.push(`success:${value}`)
        },
      })

      expect(result).toBe('accepted')
      expect(calls).toEqual([
        'capture-baseline',
        `action:${actionName}`,
        'start-polling:before-action',
        'success:accepted',
      ])
    },
  )

  it('does not arm polling when the mutation fails', async () => {
    const captureBaseline = vi.fn(() => baseline)
    const startPolling = vi.fn()
    const action = vi.fn(async () => {
      throw new Error('rejected')
    })

    await expect(
      executeStageActionWithPolling({
        captureBaseline,
        action,
        startPolling,
      }),
    ).rejects.toThrow('rejected')

    expect(captureBaseline).toHaveBeenCalledTimes(1)
    expect(startPolling).not.toHaveBeenCalled()
  })
})
