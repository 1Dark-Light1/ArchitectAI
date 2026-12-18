import type { RunDetail, RunStageSummary, RunStatus } from '@/api/types'

export type ResumeBlockReason =
  | 'pending_approval'
  | 'stage_rejected'
  | 'previous_stage_rejected'
  | 'unsupported_reason'
  | 'terminal'
  | 'busy'

export type ResumeAvailability = {
  allowed: boolean
  reason: ResumeBlockReason | null
}

const TERMINAL_STATUSES: RunStatus[] = ['COMPLETED', 'FAILED', 'CANCELLED']
const BUSY_STATUSES: RunStatus[] = ['PENDING', 'RUNNING']

const ALLOWED_PAUSED_REASONS = new Set([
  'interrupted_after_restart',
  'result_edited',
])

const REJECTED_PAUSE_REASONS = new Set([
  'stage_rejected',
  'previous_stage_rejected',
])

/**
 * A completed stage awaiting a user decision. StageStatus.PENDING is a
 * different axis and must not block Resume.
 */
export function hasCompletedStageAwaitingApproval(
  stages: RunStageSummary[],
): boolean {
  return stages.some(
    (stage) =>
      stage.status === 'COMPLETED' && stage.approval_status === 'PENDING',
  )
}

export function stageCanDecide(stage: RunStageSummary): boolean {
  return stage.status === 'COMPLETED' && stage.approval_status === 'PENDING'
}

export function canEditStage(
  stage: RunStageSummary,
  run: RunDetail,
): boolean {
  return (
    stage.status === 'COMPLETED' &&
    run.status !== 'PENDING' &&
    run.status !== 'RUNNING'
  )
}

export function canRegenerateStage(
  stage: RunStageSummary,
  run: RunDetail,
): boolean {
  return (
    (stage.approval_status === 'REJECTED' || stage.status === 'FAILED') &&
    run.status !== 'PENDING' &&
    run.status !== 'RUNNING'
  )
}

export function isPollingRunStatus(status: RunStatus | undefined): boolean {
  return status === 'PENDING' || status === 'RUNNING'
}

export function canCancelRun(run: RunDetail): boolean {
  return !TERMINAL_STATUSES.includes(run.status)
}

export function resumeAvailability(run: RunDetail): ResumeAvailability {
  if (TERMINAL_STATUSES.includes(run.status)) {
    return { allowed: false, reason: 'terminal' }
  }
  if (BUSY_STATUSES.includes(run.status)) {
    return { allowed: false, reason: 'busy' }
  }
  if (hasCompletedStageAwaitingApproval(run.stages)) {
    return { allowed: false, reason: 'pending_approval' }
  }

  if (run.status === 'NEEDS_REVIEW') {
    return run.pause_reason === 'approval_required'
      ? { allowed: true, reason: null }
      : { allowed: false, reason: 'unsupported_reason' }
  }

  if (run.status === 'PAUSED') {
    if (run.pause_reason && REJECTED_PAUSE_REASONS.has(run.pause_reason)) {
      return {
        allowed: false,
        reason:
          run.pause_reason === 'stage_rejected'
            ? 'stage_rejected'
            : 'previous_stage_rejected',
      }
    }
    if (run.pause_reason && ALLOWED_PAUSED_REASONS.has(run.pause_reason)) {
      return { allowed: true, reason: null }
    }
    return { allowed: false, reason: 'unsupported_reason' }
  }

  return { allowed: false, reason: 'unsupported_reason' }
}

export function resumeBlockMessage(reason: ResumeBlockReason | null): string {
  switch (reason) {
    case 'pending_approval':
      return 'Approve the completed stage before resuming this run.'
    case 'stage_rejected':
      return 'This run is paused after a rejected stage. Edit or regenerate the stage before resuming.'
    case 'previous_stage_rejected':
      return 'The previous stage was rejected. Edit or regenerate that stage before resuming.'
    case 'busy':
      return 'The run is currently executing or pending; wait for it to pause or review.'
    case 'terminal':
      return 'This run has already finished or was cancelled.'
    default:
      return 'This paused state cannot be resumed safely from the current view.'
  }
}
