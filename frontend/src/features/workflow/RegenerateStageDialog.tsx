import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'

import { ApiError } from '@/api/errors'
import { queryKeys } from '@/api/queryKeys'
import type { RunDetail, RunStageSummary } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { useToast } from '@/components/ui/toastContext'
import { stageLabel } from '@/lib/stages'
import { useRegenerateStage } from './hooks'
import type { PollingBaseline } from './runPolling'
import type {
  StageActionClaimOutcome,
  StageEventWatermark,
} from './stageActionGuard'
import { executeStageActionWithPolling } from './stageActionPolling'

type RegenerateStageDialogProps = {
  run: RunDetail
  stage: RunStageSummary
  captureBaseline: () => PollingBaseline
  claimStageAction: (
    stageKey: string,
    kind: 'regenerate',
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

export function RegenerateStageDialog({
  run,
  stage,
  captureBaseline,
  claimStageAction,
  releaseStageAction,
  ensureEventWatermark,
  actionPending,
  onActionQueued,
  onClose,
}: RegenerateStageDialogProps) {
  const regenerate = useRegenerateStage()
  const queryClient = useQueryClient()
  const { toast } = useToast()
  const [error, setError] = useState<string | null>(null)
  const submittingRef = useRef(false)
  const downstream = downstreamStages(run, stage.stage_key)
  const pending = regenerate.isPending || actionPending

  const apply = async () => {
    if (submittingRef.current) return
    setError(null)
    submittingRef.current = true
    let claimedOperationId: string | null = null
    try {
      const watermark = await ensureEventWatermark()
      const baseline = captureBaseline()
      const claim = await claimStageAction(
        stage.stage_key,
        'regenerate',
        baseline,
        watermark,
      )
      if (claim.status !== 'claimed') {
        setError(
          claim.status === 'busy'
            ? 'Another background operation is already pending for this stage.'
            : claim.status === 'unsupported'
              ? 'Safe cross-tab stage actions are unavailable in this browser.'
              : 'Could not persist the stage action guard. Regeneration was not started.',
        )
        return
      }
      claimedOperationId = claim.operationId
      await executeStageActionWithPolling({
        captureBaseline: () => baseline,
        action: () =>
          regenerate.mutateAsync({
            runId: run.id,
            projectId: run.project_id,
            stageKey: stage.stage_key,
          }),
        startPolling: onActionQueued,
        onSuccess: () => {
          toast({
            title: 'Regeneration queued',
            description:
              'The stage will be regenerated and downstream stages invalidated.',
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
          : 'Could not regenerate the stage. Please try again.'
      setError(message)
      if (caught instanceof ApiError && caught.status === 409) {
        void queryClient.invalidateQueries({
          queryKey: queryKeys.run(run.id),
        })
        void queryClient.invalidateQueries({
          queryKey: queryKeys.runStage(run.id, stage.stage_key),
        })
      }
      toast({
        title: 'Could not regenerate stage',
        description: message,
        tone: 'error',
      })
    } finally {
      submittingRef.current = false
    }
  }

  return (
    <Modal
      open
      onClose={pending ? () => undefined : onClose}
      title="Regenerate stage"
      description={`${stageLabel(stage.stage_key)} · revision ${stage.execution_revision}`}
    >
      <div className="space-y-4">
        <div className="rounded-[10px] border border-warning/20 bg-warning-50 px-3 py-2.5 text-[12px] leading-relaxed text-ink">
          Regeneration resets this stage, creates a new execution revision and
          invalidates downstream results. The workflow will run again in the
          background.
        </div>
        {stage.approval_status === 'REJECTED' ? (
          <div className="rounded-[10px] border border-line bg-surface-muted/40 px-3 py-2.5">
            <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
              Recovery
            </p>
            <p className="mt-1 text-[12px] leading-relaxed text-ink">
              This stage was rejected. Regeneration will create a new revision
              for review; the previous rejection details remain in stage history.
            </p>
          </div>
        ) : null}
        {downstream.length > 0 ? (
          <div>
            <p className="text-[11px] font-medium text-ink">
              Downstream stages affected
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
        {error ? (
          <div
            role="alert"
            className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger"
          >
            {error}
          </div>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={pending}
            onClick={() => void apply()}
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Regenerate stage
          </Button>
        </div>
      </div>
    </Modal>
  )
}
