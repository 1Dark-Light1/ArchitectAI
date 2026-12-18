import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Check, WandSparkles } from 'lucide-react'

import { ApiError } from '@/api/errors'
import { queryKeys } from '@/api/queryKeys'
import type { RunDetail, RunStageSummary, StageDetail } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Field, Textarea } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { useToast } from '@/components/ui/toastContext'
import { stageLabel } from '@/lib/stages'
import { useStageDetail } from './hooks'
import { useEditStageResult } from './hooks'
import type { PollingBaseline } from './runPolling'
import type {
  StageActionClaimOutcome,
  StageEventWatermark,
} from './stageActionGuard'
import { executeStageActionWithPolling } from './stageActionPolling'
import { formatValidationDetails } from './validationDetails'

type EditStageResultModalProps = {
  run: RunDetail
  stage: RunStageSummary
  captureBaseline: () => PollingBaseline
  claimStageAction: (
    stageKey: string,
    kind: 'edit',
    baseline: PollingBaseline,
    watermark: StageEventWatermark,
  ) => Promise<StageActionClaimOutcome>
  releaseStageAction: (
    stageKey: string,
    operationId: string,
  ) => Promise<boolean>
  ensureEventWatermark: () => Promise<StageEventWatermark>
  actionPending: boolean
  onActionQueued: (baseline: PollingBaseline) => void
  onClose: () => void
}

function downstreamStages(run: RunDetail, stageKey: string): RunStageSummary[] {
  const index = run.stages.findIndex((item) => item.stage_key === stageKey)
  return index === -1 ? [] : run.stages.slice(index + 1)
}

export function EditStageResultModal({
  run,
  stage,
  captureBaseline,
  claimStageAction,
  releaseStageAction,
  ensureEventWatermark,
  actionPending,
  onActionQueued,
  onClose,
}: EditStageResultModalProps) {
  const detail = useStageDetail(run.id, stage.stage_key)

  if (detail.isLoading) {
    return (
      <Modal
        open
        onClose={onClose}
        title="Edit stage result"
        description={`Loading ${stageLabel(stage.stage_key)} result…`}
      >
        <div className="space-y-2">
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-40 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      </Modal>
    )
  }

  if (detail.isError) {
    return (
      <Modal
        open
        onClose={onClose}
        title="Edit stage result"
        description={`Could not load ${stageLabel(stage.stage_key)}.`}
      >
        <div className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-3">
          <p className="flex items-center gap-2 text-[12px] text-danger">
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            The current stage result could not be loaded.
          </p>
          <div className="mt-3 flex justify-end">
            <Button variant="secondary" size="sm" onClick={onClose}>
              Close
            </Button>
          </div>
        </div>
      </Modal>
    )
  }

  if (!detail.data) return null
  return (
    <EditStageResultForm
      key={stage.stage_key}
      run={run}
      stage={stage}
      detail={detail.data}
      captureBaseline={captureBaseline}
      claimStageAction={claimStageAction}
      releaseStageAction={releaseStageAction}
      ensureEventWatermark={ensureEventWatermark}
      actionPending={actionPending}
      onActionQueued={onActionQueued}
      onClose={onClose}
    />
  )
}

function EditStageResultForm({
  run,
  stage,
  detail,
  captureBaseline,
  claimStageAction,
  releaseStageAction,
  ensureEventWatermark,
  actionPending,
  onActionQueued,
  onClose,
}: {
  run: RunDetail
  stage: RunStageSummary
  detail: StageDetail
  captureBaseline: () => PollingBaseline
  claimStageAction: (
    stageKey: string,
    kind: 'edit',
    baseline: PollingBaseline,
    watermark: StageEventWatermark,
  ) => Promise<StageActionClaimOutcome>
  releaseStageAction: (
    stageKey: string,
    operationId: string,
  ) => Promise<boolean>
  ensureEventWatermark: () => Promise<StageEventWatermark>
  actionPending: boolean
  onActionQueued: (baseline: PollingBaseline) => void
  onClose: () => void
}) {
  const edit = useEditStageResult()
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const initial = detail.content.generated_result
  const [json, setJson] = useState(() => JSON.stringify(initial ?? {}, null, 2))
  const [comment, setComment] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [details, setDetails] = useState<string[]>([])
  const [notFound, setNotFound] = useState(false)
  const [parsed, setParsed] = useState<Record<string, unknown> | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const submittingRef = useRef(false)
  const downstream = downstreamStages(run, stage.stage_key)
  const pending = edit.isPending || actionPending

  if (!initial) {
    return (
      <Modal
        open
        onClose={onClose}
        title="Edit stage result"
        description={stageLabel(stage.stage_key)}
      >
        <div className="rounded-[12px] border border-dashed border-line bg-surface-muted/30 px-4 py-6 text-center">
          <p className="text-[12px] font-medium text-ink">
            No generated result to edit.
          </p>
          <p className="mt-1 text-[11px] text-muted">
            Use Regenerate when this stage is failed or rejected without a
            result.
          </p>
          <Button variant="secondary" size="sm" className="mt-4" onClick={onClose}>
            Close
          </Button>
        </div>
      </Modal>
    )
  }

  const beginSubmit = () => {
    setError(null)
    setDetails([])
    setNotFound(false)
    let payload: unknown
    try {
      payload = JSON.parse(json)
    } catch (caught) {
      setError(
        caught instanceof Error
          ? `Invalid JSON: ${caught.message}`
          : 'Invalid JSON.',
      )
      return
    }
    if (
      typeof payload !== 'object' ||
      payload === null ||
      Array.isArray(payload)
    ) {
      setError('The payload must be a JSON object.')
      return
    }
    setParsed(payload as Record<string, unknown>)
    setConfirmOpen(true)
  }

  const apply = async () => {
    if (!parsed || submittingRef.current) return
    setError(null)
    setDetails([])
    setNotFound(false)
    submittingRef.current = true
    let claimedOperationId: string | null = null
    try {
      const watermark = await ensureEventWatermark()
      const baseline = captureBaseline()
      const claim = await claimStageAction(
        stage.stage_key,
        'edit',
        baseline,
        watermark,
      )
      if (claim.status !== 'claimed') {
        setError(
          claim.status === 'busy'
            ? 'Another background operation is already pending for this stage.'
            : claim.status === 'unsupported'
              ? 'Safe cross-tab stage actions are unavailable in this browser.'
              : 'Could not persist the stage action guard. The edit was not started.',
        )
        setConfirmOpen(false)
        return
      }
      claimedOperationId = claim.operationId
      await executeStageActionWithPolling({
        captureBaseline: () => baseline,
        action: () =>
          edit.mutateAsync({
            runId: run.id,
            projectId: run.project_id,
            stageKey: stage.stage_key,
            payload: parsed,
            comment: comment.trim() || undefined,
          }),
        startPolling: onActionQueued,
        onSuccess: () => {
          toast({
            title: 'Edit queued',
            description:
              'The result will be re-validated and downstream stages invalidated.',
            tone: 'success',
          })
          onClose()
        },
      })
    } catch (caught) {
      if (claimedOperationId) {
        await releaseStageAction(stage.stage_key, claimedOperationId)
      }
      const message =
        caught instanceof ApiError
          ? caught.message
          : 'Could not submit the edited result. Please try again.'
      setConfirmOpen(false)
      setError(message)
      if (caught instanceof ApiError) {
        setDetails(formatValidationDetails(caught.details))
        if (caught.status === 404) {
          setNotFound(true)
        }
        if (caught.status === 409) {
          // The run/stage changed under this dialog. Refresh the cached view
          // without clearing the user's draft.
          void queryClient.invalidateQueries({
            queryKey: queryKeys.run(run.id),
          })
          void queryClient.invalidateQueries({
            queryKey: queryKeys.runStage(run.id, stage.stage_key),
          })
        }
      }
      toast({
        title: 'Could not edit stage',
        description: message,
        tone: 'error',
      })
    } finally {
      submittingRef.current = false
    }
  }

  return (
    <>
      <Modal
        open
        onClose={pending ? () => undefined : onClose}
        title="Edit stage result"
        description={`${stageLabel(stage.stage_key)} · current version ${detail.version ?? '—'}`}
      >
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            beginSubmit()
          }}
        >
          <div className="rounded-[10px] border border-warning/20 bg-warning-50 px-3 py-2.5 text-[11px] leading-relaxed text-ink">
            Editing creates a new user version, re-validates the result, and
            invalidates downstream stages. Their results will be recalculated.
          </div>
          <Field label="Generated result JSON" htmlFor="edit-stage-json">
            <Textarea
              id="edit-stage-json"
              value={json}
              onChange={(event) => setJson(event.target.value)}
              className="min-h-[320px] font-mono text-[12px] leading-relaxed"
              spellCheck={false}
              disabled={pending}
              aria-describedby="edit-json-help"
            />
          </Field>
          <div id="edit-json-help" className="-mt-2 flex justify-between gap-3">
            <p className="text-[10px] leading-relaxed text-muted">
              The backend validates this object against the stage schema. JSON
              syntax is checked locally.
            </p>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={pending}
              onClick={() => {
                try {
                  setJson(JSON.stringify(JSON.parse(json), null, 2))
                  setError(null)
                } catch (caught) {
                  setError(
                    caught instanceof Error
                      ? `Invalid JSON: ${caught.message}`
                      : 'Invalid JSON.',
                  )
                }
              }}
            >
              <WandSparkles className="h-3.5 w-3.5" aria-hidden="true" />
              Format
            </Button>
          </div>
          <Field label="Change comment (optional)" htmlFor="edit-stage-comment">
            <Textarea
              id="edit-stage-comment"
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              maxLength={2000}
              className="min-h-20"
              placeholder="Why is this result being edited?"
              disabled={pending}
            />
          </Field>
          {error ? (
            <div
              role="alert"
              className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2.5 text-[12px] text-danger"
            >
              <p>{error}</p>
              {notFound ? (
                <p className="mt-2 text-[11px] leading-relaxed">
                  This stage no longer exists on the server. Your draft stays
                  in the editor and is discarded only when you explicitly close
                  this dialog.
                </p>
              ) : null}
              {details.length > 0 ? (
                <ul className="mt-2 space-y-1 text-[11px]">
                  {details.map((item, index) => (
                    <li key={`${item}-${index}`}>{item}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
          {downstream.length > 0 ? (
            <div className="rounded-[10px] border border-line bg-surface-muted/40 px-3 py-2.5 text-[11px] text-muted">
              <p className="font-medium text-ink">Downstream impact</p>
              <p className="mt-1 leading-relaxed">
                {downstream.map((item) => stageLabel(item.stage_key)).join(', ')}
              </p>
            </div>
          ) : null}
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="secondary" onClick={onClose} disabled={pending}>
              {notFound ? 'Close and discard draft' : 'Cancel'}
            </Button>
            <Button type="submit" loading={pending}>
              <Check className="h-4 w-4" aria-hidden="true" />
              Review and apply
            </Button>
          </div>
        </form>
      </Modal>

      {confirmOpen && parsed ? (
        <Modal
          open
          onClose={pending ? () => undefined : () => setConfirmOpen(false)}
          title="Confirm result edit"
          description="This change will invalidate downstream results."
        >
          <div className="space-y-4">
            <div className="rounded-[10px] border border-warning/20 bg-warning-50 px-3 py-2.5 text-[12px] leading-relaxed text-ink">
              A new user version will be created and the result will be
              re-validated. All downstream stages will be invalidated and must
              be re-run.
            </div>
            {downstream.length > 0 ? (
              <div>
                <p className="text-[11px] font-medium text-ink">
                  Affected stages
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {downstream.map((item) => (
                    <Badge key={item.stage_key} tone="warning">
                      {stageLabel(item.stage_key)}
                    </Badge>
                  ))}
                </div>
              </div>
            ) : null}
            <div className="flex justify-end gap-2">
              <Button
                variant="secondary"
                onClick={() => setConfirmOpen(false)}
                disabled={pending}
              >
                Back
              </Button>
              <Button
                variant="primary"
                loading={pending}
                onClick={() => void apply()}
              >
                Apply and invalidate downstream
              </Button>
            </div>
          </div>
        </Modal>
      ) : null}
    </>
  )
}
