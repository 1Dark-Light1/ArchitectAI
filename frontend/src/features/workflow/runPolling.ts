import type { RunDetail, RunStatus } from '@/api/types'

export type PollingMode = 'resume' | 'background'

/**
 * Stable signature of the parts of a run that change when execution advances.
 * It is used to distinguish the stale pre-action payload from a genuinely new
 * stage/run state.
 */
export function runSignature(run: RunDetail): string {
  return JSON.stringify({
    status: run.status,
    pause_reason: run.pause_reason,
    stages: run.stages.map((stage) => ({
      key: stage.stage_key,
      status: stage.status,
      approval: stage.approval_status,
      revision: stage.execution_revision,
      version: stage.version,
      completed_at: stage.completed_at,
    })),
  })
}

/** Run-level state used to decide whether a background action has finished. */
export function runStateSignature(run: RunDetail): string {
  return JSON.stringify([run.status, run.pause_reason ?? null])
}

export type PollingBaseline = {
  /** Full pre-action signature, used by resume and reload recovery. */
  signature: string | null
  /** Pre-action run status/pause reason, used by background actions. */
  runState: string | null
}

export const emptyPollingBaseline: PollingBaseline = {
  signature: null,
  runState: null,
}

/**
 * Capture the pre-mutation baseline. The caller must do this before starting
 * an edit/regenerate mutation so the first refetch cannot become the baseline.
 */
export function captureRunPollingBaseline(
  run: RunDetail | undefined,
): PollingBaseline {
  if (!run) return emptyPollingBaseline
  return {
    signature: runSignature(run),
    runState: runStateSignature(run),
  }
}

export type RunPollingInput = {
  status: RunStatus | undefined
  pauseReason?: string | null
  mode?: PollingMode
  currentSignature: string | null
  baselineSignature: string | null
  /** True while a persisted edit/regenerate action is still unresolved. */
  backgroundPending?: boolean
  /** Absolute safety deadline for the pending background action. */
  backgroundDeadline?: number
  pollingUntil: number
  now: number
}

/**
 * Decide whether the run query should keep polling.
 *
 * Resume mode:
 * - PENDING/RUNNING always poll (normal execution tracking).
 * - Terminal states never poll, even inside the resume window.
 * - PAUSED/NEEDS_REVIEW poll only while the payload is still the stale
 *   pre-resume payload captured before Resume. Once a new actual pause
 *   arrives, polling stops immediately.
 *
 * Background mode:
 * - While a persisted edit/regenerate action is pending, poll every active
 *   run state until the action is explicitly settled or the safety deadline
 *   expires. `substages_completed` is deliberately not a completion signal:
 *   the backend commits it before the final run/stage transaction.
 * - `regeneration_requested` is an intermediate state and never ends polling
 *   by itself.
 * - After the deadline polling stops. The pending action is NOT treated as
 *   completed; the UI keeps the stage locked and asks the user to verify the
 *   current backend state.
 * - Once the pending action is cleared, final pause/review states stop polling
 *   immediately; active states continue normally.
 */
export function shouldPollRun({
  status,
  pauseReason,
  mode = 'resume',
  currentSignature,
  baselineSignature,
  backgroundPending = false,
  backgroundDeadline,
  pollingUntil,
  now,
}: RunPollingInput): boolean {
  if (status === 'COMPLETED' || status === 'FAILED' || status === 'CANCELLED') {
    return false
  }

  if (mode === 'background' && backgroundPending) {
    const deadline = backgroundDeadline ?? pollingUntil
    if (now >= deadline) {
      return false
    }
    return (
      status === 'PENDING' ||
      status === 'RUNNING' ||
      status === 'PAUSED' ||
      status === 'NEEDS_REVIEW'
    )
  }

  if (status === 'PENDING' || status === 'RUNNING') {
    return true
  }

  if (status === 'PAUSED' && pauseReason === 'regeneration_requested') {
    return now < pollingUntil
  }
  if (status === 'PAUSED' || status === 'NEEDS_REVIEW') {
    const waitingForChange =
      baselineSignature !== null &&
      currentSignature !== null &&
      currentSignature === baselineSignature
    return waitingForChange && now < pollingUntil
  }
  return false
}
