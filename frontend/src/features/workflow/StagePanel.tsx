import { useEffect, useState } from 'react'
import { AlertTriangle, History, Pencil, RefreshCw } from 'lucide-react'

import type {
  RunDetail,
  RunStageResult,
  RunStageSummary,
  SubstageAttempt,
  ValidationPayload,
} from '@/api/types'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { Skeleton } from '@/components/ui/Skeleton'
import { Tabs, type TabItem } from '@/components/ui/Tabs'
import { formatDateTime, humanizeEnum } from '@/lib/format'
import { stageLabel } from '@/lib/stages'
import { EditStageResultModal } from './EditStageResultModal'
import { RegenerateStageDialog } from './RegenerateStageDialog'
import type { PollingBaseline } from './runPolling'
import {
  isStageActionTimedOut,
  type PendingStageAction,
  type StageActionClaimOutcome,
  type StageActionKind,
  type StageEventWatermark,
} from './stageActionGuard'
import { StageResultView } from './StageResultView'
import { StageDecisionDialog } from './StageDecisionDialog'
import { StageValidationView } from './StageValidationView'
import { SubstageDetailModal } from './SubstageDetailModal'
import { SubstageList } from './SubstageList'
import {
  canEditStage,
  canRegenerateStage,
  stageCanDecide,
} from './workflowState'
import { useStageDetail } from './hooks'

type StagePanelProps = {
  run: RunDetail
  stage: RunStageSummary
  result: RunStageResult | undefined
  resultsLoading: boolean
  resultsError: boolean
  onRetryResults: () => void
  captureBaseline: () => PollingBaseline
  claimStageAction: (
    stageKey: string,
    kind: StageActionKind,
    baseline: PollingBaseline,
    watermark: StageEventWatermark,
  ) => Promise<StageActionClaimOutcome>
  releaseStageAction: (
    stageKey: string,
    operationId: string,
  ) => Promise<boolean>
  locksAvailable: boolean
  ensureEventWatermark: () => Promise<StageEventWatermark>
  pendingAction?: PendingStageAction
  onCheckStatus: () => void
  checkingStatus: boolean
  onActionQueued: (baseline: PollingBaseline) => void
}

function authorLabel(value: string): string {
  if (value === 'LLM') return 'LLM'
  if (value === 'USER') return 'User'
  return humanizeEnum(value)
}

export function StagePanel({
  run,
  stage,
  result,
  resultsLoading,
  resultsError,
  onRetryResults,
  captureBaseline,
  claimStageAction,
  releaseStageAction,
  locksAvailable,
  ensureEventWatermark,
  pendingAction,
  onCheckStatus,
  checkingStatus,
  onActionQueued,
}: StagePanelProps) {
  const [tab, setTab] = useState('result')
  const [attempt, setAttempt] = useState<SubstageAttempt | null>(null)
  const [decision, setDecision] = useState<'approve' | 'reject' | null>(null)
  const [editOpen, setEditOpen] = useState(false)
  const [regenerateOpen, setRegenerateOpen] = useState(false)
  const detail = useStageDetail(
    run.id,
    stage.stage_key,
    tab === 'versions',
  )

  const refetchDetail = detail.refetch
  useEffect(() => {
    // The run summary already shows the new version, but the version history
    // may have been cached before the background edit/regenerate finished.
    if (tab === 'versions') {
      void refetchDetail()
    }
  }, [tab, refetchDetail])

  const tabs: TabItem[] = [
    { value: 'result', label: 'Result' },
    { value: 'validation', label: 'Validation' },
    {
      value: 'attempts',
      label: 'Attempts',
      count: stage.substages_total,
    },
    {
      value: 'versions',
      label: 'Versions',
      count: detail.data?.versions.length,
    },
  ]

  const content = result?.content ?? detail.data?.content
  const validation: ValidationPayload | null =
    result?.validation ?? detail.data?.validation ?? null
  const actionPending = Boolean(pendingAction)
  const actionTimedOut = pendingAction
    ? isStageActionTimedOut(pendingAction)
    : false
  const actionLabel = pendingAction?.kind === 'edit' ? 'Edit' : 'Regenerate'
  const stageActionAvailable =
    canEditStage(stage, run) || canRegenerateStage(stage, run)
  const locksUnavailable = stageActionAvailable && !locksAvailable

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle>{stageLabel(stage.stage_key)}</CardTitle>
            <CardDescription>
              Revision {stage.execution_revision}
              {stage.version !== null ? ` · Version ${stage.version}` : ''}
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={stage.status} />
            {stage.approval_status !== 'NOT_REQUIRED' ? (
              <StatusBadge status={stage.approval_status} />
            ) : null}
            {stageCanDecide(stage) && !actionPending ? (
              <div className="flex items-center gap-1.5">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setDecision('approve')}
                >
                  Approve
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => setDecision('reject')}
                >
                  Reject
                </Button>
              </div>
            ) : null}
            {canEditStage(stage, run) && !actionPending && locksAvailable ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setEditOpen(true)}
              >
                <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                Edit result
              </Button>
            ) : null}
            {canRegenerateStage(stage, run) && !actionPending && locksAvailable ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setRegenerateOpen(true)}
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Regenerate
              </Button>
            ) : null}
          </div>
        </div>
        <Tabs
          ariaLabel="Stage details"
          value={tab}
          onChange={setTab}
          items={tabs}
          className="mt-4 overflow-x-auto"
        />
      </CardHeader>
      <CardContent>
        {locksUnavailable ? (
          <div className="mb-4 rounded-[10px] border border-warning/25 bg-warning-50 px-3 py-3">
            <p className="text-[12px] font-medium text-ink">
              Safe stage actions are unavailable
            </p>
            <p className="mt-1.5 text-[11px] leading-relaxed text-muted">
              This browser does not provide the Web Locks API, so cross-tab
              Edit/Regenerate cannot be claimed atomically. No unsafe
              localStorage-only fallback is used.
            </p>
          </div>
        ) : null}
        {pendingAction ? (
          <div className="mb-4 rounded-[10px] border border-warning/25 bg-warning-50 px-3 py-3">
            <p className="flex items-center gap-2 text-[12px] font-medium text-ink">
              <RefreshCw
                className="h-4 w-4 animate-spin text-warning"
                aria-hidden="true"
              />
              {actionLabel} in progress
            </p>
            <p className="mt-1.5 text-[11px] leading-relaxed text-muted">
              {actionTimedOut
                ? 'The backend has not confirmed completion within 10 minutes. Polling stopped, and stage actions stay locked until the current state is verified. This guard is local to this browser; another browser or device could still start a conflicting operation.'
                : 'Waiting for the backend to finish the background operation. Stage actions stay locked until completion is confirmed.'}
            </p>
            <Button
              variant="secondary"
              size="sm"
              className="mt-3"
              loading={checkingStatus}
              onClick={onCheckStatus}
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Check current status
            </Button>
          </div>
        ) : null}
        {tab === 'result' ? (
          resultsLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-5 w-1/2" />
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-24 w-full" />
            </div>
          ) : resultsError ? (
            <div className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-3">
              <p className="flex items-center gap-2 text-[12px] text-danger">
                <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                Could not load the stage results.
              </p>
              <Button
                variant="secondary"
                size="sm"
                className="mt-3"
                onClick={onRetryResults}
              >
                Retry
              </Button>
            </div>
          ) : content ? (
            <StageResultView stageKey={stage.stage_key} content={content} />
          ) : (
            <StageResultView stageKey={stage.stage_key} content={{}} />
          )
        ) : tab === 'validation' ? (
          <StageValidationView validation={validation} />
        ) : tab === 'attempts' ? (
          <>
            <div className="mb-3 flex items-center gap-2 text-[11px] text-muted">
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              Persisted attempts for this stage revision.
            </div>
            <SubstageList
              runId={run.id}
              stageKey={stage.stage_key}
              onSelect={setAttempt}
            />
          </>
        ) : (
          <div>
            {detail.isLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-6 w-1/2" />
                <Skeleton className="h-16 w-full" />
                <Skeleton className="h-16 w-full" />
              </div>
            ) : detail.isError ? (
              <div className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-3">
                <p className="text-[12px] text-danger">
                  Could not load the stage version history.
                </p>
                <Button
                  variant="secondary"
                  size="sm"
                  className="mt-3"
                  onClick={() => void detail.refetch()}
                >
                  Retry
                </Button>
              </div>
            ) : detail.data && detail.data.versions.length > 0 ? (
              <ol className="space-y-2">
                {detail.data.versions.map((version) => (
                  <li
                    key={version.version}
                    className="rounded-[10px] border border-line px-3 py-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge tone="neutral">Version {version.version}</Badge>
                        <Badge tone={version.author_type === 'USER' ? 'primary' : 'info'}>
                          {authorLabel(version.author_type)}
                        </Badge>
                      </div>
                      <span className="text-[10px] text-muted">
                        {formatDateTime(version.created_at)}
                      </span>
                    </div>
                    {version.change_reason ? (
                      <p className="mt-1.5 text-[11px] leading-relaxed text-muted">
                        {version.change_reason}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-[12px] text-muted">
                No result versions have been recorded for this stage.
              </p>
            )}
          </div>
        )}
      </CardContent>

      {attempt ? (
        <SubstageDetailModal
          runId={run.id}
          stageKey={stage.stage_key}
          attempt={attempt}
          onClose={() => setAttempt(null)}
        />
      ) : null}
      {decision ? (
        <StageDecisionDialog
          mode={decision}
          runId={run.id}
          projectId={run.project_id}
          stage={stage}
          onClose={() => setDecision(null)}
        />
      ) : null}
      {editOpen ? (
        <EditStageResultModal
          run={run}
          stage={stage}
          captureBaseline={captureBaseline}
          claimStageAction={claimStageAction}
          releaseStageAction={releaseStageAction}
          ensureEventWatermark={ensureEventWatermark}
          actionPending={actionPending}
          onActionQueued={onActionQueued}
          onClose={() => setEditOpen(false)}
        />
      ) : null}
      {regenerateOpen ? (
        <RegenerateStageDialog
          run={run}
          stage={stage}
          captureBaseline={captureBaseline}
          claimStageAction={claimStageAction}
          releaseStageAction={releaseStageAction}
          ensureEventWatermark={ensureEventWatermark}
          actionPending={actionPending}
          onActionQueued={onActionQueued}
          onClose={() => setRegenerateOpen(false)}
        />
      ) : null}
    </Card>
  )
}
