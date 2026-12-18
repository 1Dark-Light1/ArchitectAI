import type { QueryClient } from '@tanstack/react-query'

import { queryKeys } from '@/api/queryKeys'
import type { RunDetail, RunEvent } from '@/api/types'
import {
  runStateSignature,
} from './runPolling'
import type { PendingStageAction } from './stageActionGuard'

/**
 * Events returned by GET /runs/{id}/events are newest first. The watermark
 * captures the newest event visible before the action, so older
 * RESULT_REVALIDATED/RUN_FAILED events from previous edits are ignored.
 */
export function eventsAfterWatermark(
  events: RunEvent[],
  action: PendingStageAction,
): RunEvent[] {
  if (action.eventWatermarkId) {
    const index = events.findIndex(
      (event) => event.id === action.eventWatermarkId,
    )
    if (index >= 0) return events.slice(0, index)
  }
  if (action.eventWatermarkAt) {
    const watermark = Date.parse(action.eventWatermarkAt)
    if (!Number.isNaN(watermark)) {
      return events.filter((event) => {
        const createdAt = Date.parse(event.created_at)
        return !Number.isNaN(createdAt) && createdAt > watermark
      })
    }
  }
  return []
}

function hasStageEvent(
  events: RunEvent[],
  action: PendingStageAction,
  types: string[],
): boolean {
  return eventsAfterWatermark(events, action).some(
    (event) =>
      event.stage_key === action.stageKey && types.includes(event.event_type),
  )
}

/**
 * Decide whether the backend has confirmed completion of a pending action.
 *
 * - PENDING/RUNNING and `regeneration_requested` are never final.
 * - For EDIT, completion is confirmed by a newer persisted
 *   RESULT_REVALIDATED/RUN_FAILED event for this stage. A changed PAUSED/
 *   NEEDS_REVIEW state alone is not enough, because the run can move for an
 *   unrelated reason while the background re-validation is still running.
 *   A changed terminal state is accepted as a failure/external-abort signal.
 * - For REGENERATE, a run state different from the pre-action state is the
 *   final pause/review/terminal state; a same terminal state requires a newer
 *   RUN_FAILED event.
 * - An unknown state is not completion. The UI keeps the guard and asks the
 *   user to verify again.
 */
export function isStageActionSettled(
  action: PendingStageAction,
  run: RunDetail,
  events: RunEvent[],
): boolean {
  if (run.status === 'PENDING' || run.status === 'RUNNING') return false
  if (run.pause_reason === 'regeneration_requested') return false

  const stateChanged =
    runStateSignature(run) !== action.baseline.runState

  if (action.kind === 'edit') {
    if (
      hasStageEvent(events, action, ['RESULT_REVALIDATED', 'RUN_FAILED'])
    ) {
      return true
    }
    return (
      stateChanged &&
      (run.status === 'COMPLETED' ||
        run.status === 'FAILED' ||
        run.status === 'CANCELLED')
    )
  }

  if (stateChanged) return true
  return hasStageEvent(events, action, ['RUN_FAILED'])
}

/**
 * Invalidate everything that can change when an edit/regenerate settles.
 * Invalidation happens after the backend completion signal, so the first
 * refetch must contain the final content/validation, not the stale pre-202
 * payload.
 */
export function invalidateStageActionResult(
  queryClient: QueryClient,
  runId: string,
  projectId: string,
  stageKey: string,
): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.run(runId) })
  void queryClient.invalidateQueries({
    queryKey: queryKeys.runStage(runId, stageKey),
  })
  void queryClient.invalidateQueries({
    queryKey: queryKeys.runSubstages(runId, stageKey),
  })
  void queryClient.invalidateQueries({
    queryKey: queryKeys.runResults(runId),
  })
  void queryClient.invalidateQueries({ queryKey: queryKeys.projects })
  void queryClient.invalidateQueries({
    queryKey: queryKeys.project(projectId),
  })
  void queryClient.invalidateQueries({
    queryKey: queryKeys.projectRuns(projectId),
  })
  void queryClient.invalidateQueries({ queryKey: queryKeys.statistics })
}
