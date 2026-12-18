import { useState } from 'react'
import { Play, RefreshCw, XCircle } from 'lucide-react'

import { ApiError } from '@/api/errors'
import type { RunDetail } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { useToast } from '@/components/ui/toastContext'
import { ConfirmRunActionDialog } from './ConfirmRunActionDialog'
import {
  canCancelRun,
  resumeAvailability,
  resumeBlockMessage,
} from './workflowState'
import { useCancelRun, useResumeRun } from './hooks'

export function RunActions({
  run,
  backgroundPending = false,
  onResumeRequested,
  onCheckStatus,
  checkingStatus = false,
}: {
  run: RunDetail
  backgroundPending?: boolean
  onResumeRequested?: () => void
  onCheckStatus?: () => void
  checkingStatus?: boolean
}) {
  const resume = useResumeRun()
  const cancel = useCancelRun()
  const { toast } = useToast()
  const [cancelOpen, setCancelOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const availability = resumeAvailability(run)
  const canCancel = canCancelRun(run)
  const showBlockMessage =
    !availability.allowed &&
    availability.reason !== 'terminal' &&
    availability.reason !== null
  const message = showBlockMessage
    ? resumeBlockMessage(availability.reason)
    : null

  const onResume = async () => {
    setError(null)
    try {
      await resume.mutateAsync({
        runId: run.id,
        projectId: run.project_id,
      })
      onResumeRequested?.()
      toast({
        title: 'Run resumed',
        description: 'The workflow was queued to continue.',
        tone: 'success',
      })
    } catch (caught) {
      const text =
        caught instanceof ApiError
          ? caught.message
          : 'Could not resume the run. Please try again.'
      setError(text)
      toast({ title: 'Could not resume run', description: text, tone: 'error' })
    }
  }

  const onCancel = async () => {
    setError(null)
    try {
      await cancel.mutateAsync({
        runId: run.id,
        projectId: run.project_id,
      })
      setCancelOpen(false)
      toast({ title: 'Run cancelled', tone: 'success' })
    } catch (caught) {
      const text =
        caught instanceof ApiError
          ? caught.message
          : 'Could not cancel the run. Please try again.'
      setError(text)
      toast({ title: 'Could not cancel run', description: text, tone: 'error' })
    }
  }

  if (backgroundPending) {
    // Resume and cancel both race with the in-flight edit/regenerate
    // finalization: resume starts a second executor, while cancel would be
    // overwritten when the background action commits its final run state.
    return (
      <div className="flex max-w-sm flex-col items-end gap-2">
        <p className="text-right text-[10px] leading-relaxed text-muted">
          A stage background operation is in progress. Resume and cancel are
          locked until the backend state is confirmed; cancelling now would race
          with the operation finalization.
        </p>
        {onCheckStatus ? (
          <Button
            variant="secondary"
            size="sm"
            loading={checkingStatus}
            onClick={onCheckStatus}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Check current status
          </Button>
        ) : null}
        {error ? (
          <p className="max-w-xs text-right text-[10px] text-danger" role="alert">
            {error}
          </p>
        ) : null}
      </div>
    )
  }

  if (!availability.allowed && !canCancel && !message) return null

  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap justify-end gap-2">
        {availability.allowed ? (
          <Button
            variant="primary"
            size="sm"
            loading={resume.isPending}
            onClick={() => void onResume()}
          >
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            Resume
          </Button>
        ) : null}
        {canCancel ? (
          <Button
            variant="danger"
            size="sm"
            loading={cancel.isPending}
            onClick={() => setCancelOpen(true)}
          >
            <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
            Cancel
          </Button>
        ) : null}
      </div>
      {message ? (
        <p className="max-w-xs text-right text-[10px] leading-relaxed text-muted">
          {message}
        </p>
      ) : null}
      {error ? (
        <p className="max-w-xs text-right text-[10px] text-danger" role="alert">
          {error}
        </p>
      ) : null}

      {cancelOpen ? (
        <ConfirmRunActionDialog
          title="Cancel workflow run"
          description="This stops the run and prevents further stage execution."
          confirmLabel="Cancel run"
          loading={cancel.isPending}
          onClose={() => setCancelOpen(false)}
          onConfirm={() => void onCancel()}
        >
          <p className="text-[12px] leading-relaxed text-muted">
            The current run will be marked as cancelled. This action cannot be
            undone from the interface.
          </p>
        </ConfirmRunActionDialog>
      ) : null}
    </div>
  )
}
