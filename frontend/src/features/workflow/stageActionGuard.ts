import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import type { PollingBaseline } from './runPolling'

/**
 * Persisted, per-run stage action guard.
 *
 * Known limitation: this is a frontend guard. Web Locks makes the
 * check-and-write critical section atomic across tabs in the same browser
 * profile/origin, but it cannot prevent a conflicting operation started from
 * another browser, device, or a direct API client. The backend remains the
 * final authority and still returns 409 for invalid stage states.
 */
export type StageActionKind = 'edit' | 'regenerate'

export type StageEventWatermark = {
  /** Latest event id visible before the action; used to ignore old events. */
  id: string | null
  /** Server timestamp fallback when the id is not present in the current page. */
  at: string | null
}

export type PendingStageAction = {
  operationId: string
  stageKey: string
  kind: StageActionKind
  baseline: PollingBaseline
  startedAt: number
  expiresAt: number
  eventWatermarkId: string | null
  eventWatermarkAt: string | null
}

export type StageActionClaimOutcome =
  | { status: 'claimed'; operationId: string }
  | { status: 'busy' | 'unsupported' | 'storage_error' }

export const STAGE_ACTION_TIMEOUT_MS = 10 * 60_000

const STORAGE_VERSION = 1

export function stageActionStorageKey(runId: string): string {
  return `architectai.stage-actions.v${STORAGE_VERSION}.${runId}`
}

export function stageActionLockName(
  runId: string,
  stageKey: string,
): string {
  return `architectai:stage-action:${runId}:${stageKey}`
}

export function isWebLocksAvailable(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    typeof navigator.locks?.request === 'function'
  )
}

function createOperationId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  return `op-${Date.now()}-${Math.random().toString(36).slice(2)}`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function parsePendingAction(value: unknown): PendingStageAction | null {
  if (!isRecord(value)) return null
  if (typeof value.operationId !== 'string' || !value.operationId) return null
  if (typeof value.stageKey !== 'string' || !value.stageKey) return null
  if (value.kind !== 'edit' && value.kind !== 'regenerate') return null
  if (!isRecord(value.baseline)) return null
  const baseline = value.baseline
  const signature =
    typeof baseline.signature === 'string' ? baseline.signature : null
  const runState =
    typeof baseline.runState === 'string' ? baseline.runState : null
  if (typeof value.startedAt !== 'number') return null
  if (typeof value.expiresAt !== 'number') return null
  return {
    operationId: value.operationId,
    stageKey: value.stageKey,
    kind: value.kind,
    baseline: { signature, runState },
    startedAt: value.startedAt,
    expiresAt: value.expiresAt,
    eventWatermarkId:
      typeof value.eventWatermarkId === 'string'
        ? value.eventWatermarkId
        : null,
    eventWatermarkAt:
      typeof value.eventWatermarkAt === 'string'
        ? value.eventWatermarkAt
        : null,
  }
}

export function readPendingStageActions(
  runId: string | undefined,
  storage: Pick<Storage, 'getItem'> = window.localStorage,
): Record<string, PendingStageAction> {
  if (!runId) return {}
  try {
    const raw = storage.getItem(stageActionStorageKey(runId))
    if (!raw) return {}
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed)) return {}
    const actions = parsed.actions
    if (!isRecord(actions)) return {}
    const result: Record<string, PendingStageAction> = {}
    for (const [key, value] of Object.entries(actions)) {
      const action = parsePendingAction(value)
      if (action && action.stageKey === key) result[key] = action
    }
    return result
  } catch {
    return {}
  }
}

export function writePendingStageActions(
  runId: string | undefined,
  actions: Record<string, PendingStageAction>,
  storage: Pick<Storage, 'setItem' | 'removeItem'> = window.localStorage,
): boolean {
  if (!runId) return false
  try {
    if (Object.keys(actions).length === 0) {
      storage.removeItem(stageActionStorageKey(runId))
      return true
    }
    storage.setItem(
      stageActionStorageKey(runId),
      JSON.stringify({ version: STORAGE_VERSION, actions }),
    )
    return true
  } catch {
    // Storage may be unavailable (private mode, quota). A claim must fail
    // safely rather than falling back to a non-atomic in-memory check.
    return false
  }
}

export function isStageActionTimedOut(
  action: PendingStageAction,
  now = Date.now(),
): boolean {
  return now >= action.expiresAt
}

export function latestStageActionDeadline(
  actions: PendingStageAction[],
): number {
  return actions.reduce(
    (latest, action) => Math.max(latest, action.expiresAt),
    0,
  )
}

async function runWithStageActionLock<T>(
  runId: string | undefined,
  stageKey: string,
  callback: () => T | Promise<T>,
): Promise<{ status: 'ok'; value: T } | { status: 'unsupported' }> {
  if (!runId || !isWebLocksAvailable()) return { status: 'unsupported' }
  try {
    const value = await navigator.locks.request(
      stageActionLockName(runId, stageKey),
      { mode: 'exclusive' },
      callback,
    )
    return { status: 'ok', value }
  } catch {
    return { status: 'unsupported' }
  }
}

export function useStageActionGuard(runId: string | undefined) {
  const [actions, setActions] = useState<Record<string, PendingStageAction>>(
    () => readPendingStageActions(runId),
  )
  const actionsRef = useRef(actions)
  const runIdRef = useRef(runId)

  const syncActions = useCallback(
    (next: Record<string, PendingStageAction>) => {
      actionsRef.current = next
      setActions(next)
    },
    [],
  )

  useEffect(() => {
    runIdRef.current = runId
  }, [runId])

  useEffect(() => {
    if (!runId) return
    const key = stageActionStorageKey(runId)
    const sync = (event: StorageEvent) => {
      if (event.key !== key) return
      syncActions(readPendingStageActions(runId))
    }
    window.addEventListener('storage', sync)
    return () => window.removeEventListener('storage', sync)
  }, [runId, syncActions])

  const claim = useCallback(
    async (
      stageKey: string,
      kind: StageActionKind,
      baseline: PollingBaseline,
      watermark: StageEventWatermark,
    ): Promise<StageActionClaimOutcome> => {
      const result = await runWithStageActionLock(
        runIdRef.current,
        stageKey,
        () => {
          const stored = readPendingStageActions(runIdRef.current)
          if (stored[stageKey]) {
            syncActions(stored)
            return { status: 'busy' as const }
          }
          const now = Date.now()
          const operationId = createOperationId()
          const action: PendingStageAction = {
            operationId,
            stageKey,
            kind,
            baseline,
            startedAt: now,
            expiresAt: now + STAGE_ACTION_TIMEOUT_MS,
            eventWatermarkId: watermark.id,
            eventWatermarkAt: watermark.at,
          }
          const next = { ...stored, [stageKey]: action }
          if (!writePendingStageActions(runIdRef.current, next)) {
            return { status: 'storage_error' as const }
          }
          syncActions(next)
          return { status: 'claimed' as const, operationId }
        },
      )
      if (result.status === 'unsupported') {
        return { status: 'unsupported' }
      }
      return result.value
    },
    [syncActions],
  )

  const release = useCallback(
    async (stageKey: string, operationId: string): Promise<boolean> => {
      const result = await runWithStageActionLock(
        runIdRef.current,
        stageKey,
        () => {
          const stored = readPendingStageActions(runIdRef.current)
          const current = stored[stageKey]
          if (!current || current.operationId !== operationId) {
            syncActions(stored)
            return false
          }
          const next = { ...stored }
          delete next[stageKey]
          if (!writePendingStageActions(runIdRef.current, next)) {
            return false
          }
          syncActions(next)
          return true
        },
      )
      return result.status === 'ok' ? result.value : false
    },
    [syncActions],
  )

  const pendingActions = useMemo(() => Object.values(actions), [actions])

  return {
    pendingActions,
    locksAvailable: isWebLocksAvailable(),
    claim,
    release,
  }
}
