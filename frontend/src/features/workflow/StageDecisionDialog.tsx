import { useState } from 'react'

import { ApiError, fieldErrors } from '@/api/errors'
import type { RunStageSummary } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Field, Textarea } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { useToast } from '@/components/ui/toastContext'
import { stageLabel } from '@/lib/stages'
import { useApproveStage, useRejectStage } from './hooks'

type StageDecisionDialogProps = {
  mode: 'approve' | 'reject'
  runId: string
  projectId: string
  stage: RunStageSummary
  onClose: () => void
}

export function StageDecisionDialog({
  mode,
  runId,
  projectId,
  stage,
  onClose,
}: StageDecisionDialogProps) {
  const approve = useApproveStage()
  const reject = useRejectStage()
  const { toast } = useToast()
  const [comment, setComment] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [commentError, setCommentError] = useState<string | null>(null)
  const pending = approve.isPending || reject.isPending
  const isReject = mode === 'reject'

  const submit = async () => {
    setError(null)
    setCommentError(null)
    const trimmed = comment.trim()
    if (isReject && !trimmed) {
      setCommentError('A rejection comment is required.')
      return
    }

    try {
      if (isReject) {
        await reject.mutateAsync({
          runId,
          projectId,
          stageKey: stage.stage_key,
          comment: trimmed,
        })
        toast({
          title: 'Stage rejected',
          description:
            'The run is paused. Stage recovery will be available in a later phase.',
          tone: 'success',
        })
      } else {
        await approve.mutateAsync({
          runId,
          projectId,
          stageKey: stage.stage_key,
          comment: trimmed || undefined,
        })
        toast({
          title: 'Stage approved',
          description: 'Resume the run when you are ready to continue.',
          tone: 'success',
        })
      }
      onClose()
    } catch (caught) {
      const message =
        caught instanceof ApiError
          ? caught.message
          : 'Could not record the stage decision. Please try again.'
      if (caught instanceof ApiError) {
        const fieldMap = fieldErrors(caught)
        if (fieldMap.comment) setCommentError(fieldMap.comment)
      }
      setError(message)
      toast({
        title: isReject ? 'Could not reject stage' : 'Could not approve stage',
        description: message,
        tone: 'error',
      })
    }
  }

  return (
    <Modal
      open
      onClose={pending ? () => undefined : onClose}
      title={isReject ? 'Reject stage' : 'Approve stage'}
      description={`${stageLabel(stage.stage_key)} · revision ${stage.execution_revision}`}
    >
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        {error ? (
          <div
            role="alert"
            className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger"
          >
            {error}
          </div>
        ) : null}
        {isReject ? (
          <p className="text-[12px] leading-relaxed text-muted">
            Rejecting stops the run. A comment is required so the reason is
            preserved with the workflow history.
          </p>
        ) : (
          <p className="text-[12px] leading-relaxed text-muted">
            Approving records your decision. The next stage is not started until
            you explicitly resume the run.
          </p>
        )}
        <Field
          label={isReject ? 'Rejection comment' : 'Approval comment (optional)'}
          htmlFor="stage-decision-comment"
          error={commentError ?? undefined}
        >
          <Textarea
            id="stage-decision-comment"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder={
              isReject
                ? 'Explain what should be changed…'
                : 'Optional context for the approval…'
            }
            disabled={pending}
            autoFocus
            maxLength={2000}
          />
        </Field>
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant={isReject ? 'danger' : 'primary'}
            loading={pending}
          >
            {isReject ? 'Reject stage' : 'Approve stage'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
