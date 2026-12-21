import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, Navigate, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, FolderX, Network } from 'lucide-react'

import { ApiError } from '@/api/errors'
import { queryKeys } from '@/api/queryKeys'
import * as runsApi from '@/api/runs'
import { Button } from '@/components/ui/Button'
import { buttonClasses } from '@/components/ui/buttonStyles'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Skeleton } from '@/components/ui/Skeleton'
import { useProject } from '@/features/projects/hooks'
import { RunActions } from './RunActions'
import { RunEvents } from './RunEvents'
import { KnowledgeSnapshotCard } from './KnowledgeSnapshotCard'
import { RunHeader } from './RunHeader'
import { RunUsageCard } from './RunUsageCard'
import { StagePanel } from './StagePanel'
import { StageTimeline } from './StageTimeline'
import { isPollingRunStatus } from './workflowState'
import {
  useRun,
  useRunEvents,
  useRunKnowledge,
  useRunResults,
} from './hooks'
import {
  invalidateStageActionResult,
  isStageActionSettled,
} from './stageActionCompletion'
import {
  isStageActionTimedOut,
  latestStageActionDeadline,
  useStageActionGuard,
  type StageEventWatermark,
} from './stageActionGuard'

export function WorkflowRunPage() {
  const { runId } = useParams<{ runId: string }>()
  if (!runId) return <Navigate to="/workflow" replace />
  return <WorkflowRunPageContent key={runId} runId={runId} />
}

function WorkflowRunPageContent({ runId }: { runId: string }) {
  const [selectedStageKey, setSelectedStageKey] = useState<string | null>(null)
  const [eventsLimit, setEventsLimit] = useState(50)
  const [now, setNow] = useState(() => Date.now())
  const queryClient = useQueryClient()

  const stageActionGuard = useStageActionGuard(runId)
  const pendingActions = stageActionGuard.pendingActions
  const backgroundPending = pendingActions.length > 0
  const backgroundDeadline = latestStageActionDeadline(pendingActions)

  const runQuery = useRun(runId, {
    backgroundPending,
    backgroundDeadline,
  })
  const currentRun = runQuery.data
  const endRunPolling = runQuery.endPolling
  const releaseStageAction = stageActionGuard.release
  const projectQuery = useProject(currentRun?.project_id)
  const activePendingActions = pendingActions.filter(
    (action) => !isStageActionTimedOut(action, now),
  )
  const isPolling =
    isPollingRunStatus(currentRun?.status) ||
    activePendingActions.length > 0
  const resultsQuery = useRunResults(runId, isPolling, runQuery.isSuccess)
  const knowledgeQuery = useRunKnowledge(
    runId,
    Boolean(runQuery.data) && (runQuery.data?.knowledge_mode ?? 'baseline') !== 'baseline',
  )
  const eventsQuery = useRunEvents(
    runId,
    eventsLimit,
    0,
    isPolling,
    runQuery.isSuccess,
  )

  useEffect(() => {
    if (!backgroundPending) return
    const nextDeadline = pendingActions
      .map((action) => action.expiresAt)
      .filter((deadline) => deadline > now)
      .sort((left, right) => left - right)[0]
    if (nextDeadline === undefined) return
    const timer = window.setTimeout(
      () => setNow(Date.now()),
      Math.max(0, nextDeadline - Date.now()) + 50,
    )
    return () => window.clearTimeout(timer)
  }, [backgroundPending, pendingActions, now])

  useEffect(() => {
    let cancelled = false
    const run = currentRun
    if (!run || pendingActions.length === 0) return
    const actionEvents = eventsQuery.data?.items ?? []
    const settled = pendingActions.filter((action) =>
      isStageActionSettled(action, run, actionEvents),
    )
    if (settled.length === 0) return

    const settle = async () => {
      const released: typeof settled = []
      for (const action of settled) {
        const didRelease = await releaseStageAction(
          action.stageKey,
          action.operationId,
        )
        if (didRelease) released.push(action)
      }
      if (cancelled || released.length === 0) return
      for (const action of released) {
        invalidateStageActionResult(
          queryClient,
          run.id,
          run.project_id,
          action.stageKey,
        )
      }
      endRunPolling()
    }
    void settle()
    return () => {
      cancelled = true
    }
  }, [
    currentRun,
    endRunPolling,
    eventsQuery.data,
    pendingActions,
    queryClient,
    releaseStageAction,
  ])

  const ensureEventWatermark = async (): Promise<StageEventWatermark> => {
    try {
      const latest = await runsApi.getRunEvents(runId, { limit: 1 })
      const item = latest.items[0]
      return {
        id: item?.id ?? null,
        at: item?.created_at ?? new Date().toISOString(),
      }
    } catch {
      const cached = eventsQuery.data?.items[0]
      return {
        id: cached?.id ?? null,
        at: cached?.created_at ?? new Date().toISOString(),
      }
    }
  }

  const checkPendingStatus = () => {
    setNow(Date.now())
    if (runId) {
      void queryClient.invalidateQueries({ queryKey: queryKeys.run(runId) })
    }
  }

  if (runQuery.isLoading) {
    return (
      <div>
        <Skeleton className="h-4 w-28" />
        <Skeleton className="mt-5 h-40 w-full rounded-card" />
        <div className="mt-4 grid gap-4 xl:grid-cols-2">
          <Skeleton className="h-96 rounded-card" />
          <Skeleton className="h-96 rounded-card" />
        </div>
      </div>
    )
  }

  if (runQuery.isError) {
    const notFound =
      runQuery.error instanceof ApiError && runQuery.error.status === 404
    return (
      <div>
        <Link
          to="/workflow"
          className="mb-5 inline-flex items-center gap-1.5 text-[12px] font-medium text-muted hover:text-ink"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          All workflows
        </Link>
        {notFound ? (
          <EmptyState
            icon={FolderX}
            title="Workflow run not found"
            description="This run does not exist or is no longer available."
            action={
              <Link
                to="/workflow"
                className="inline-flex h-10 items-center justify-center rounded-[10px] border border-line bg-surface px-4 text-[13px] font-medium text-ink hover:bg-surface-muted"
              >
                Back to workflows
              </Link>
            }
          />
        ) : (
          <EmptyState
            icon={AlertTriangle}
            title="Could not load workflow run"
            description={
              runQuery.error instanceof Error
                ? runQuery.error.message
                : 'The workflow API did not respond.'
            }
            action={
              <Button
                variant="secondary"
                onClick={() => void runQuery.refetch()}
              >
                Retry
              </Button>
            }
          />
        )}
      </div>
    )
  }

  const run = runQuery.data
  if (!run) return null

  const stages = run.stages
  const defaultStage =
    stages.find((stage) => stage.status === 'RUNNING') ??
    stages.find((stage) => stage.status === 'COMPLETED') ??
    stages[0]
  const activeStageKey =
    selectedStageKey && stages.some((stage) => stage.stage_key === selectedStageKey)
      ? selectedStageKey
      : defaultStage?.stage_key ?? null
  const stage = stages.find((item) => item.stage_key === activeStageKey)
  const result = resultsQuery.data?.stages.find(
    (item) => item.stage_key === activeStageKey,
  )
  const events = eventsQuery.data?.items ?? []
  const totalEvents = eventsQuery.data?.total ?? 0
  const canLoadMore = events.length < Math.min(totalEvents, 200)

  if (!stage) {
    return (
      <div>
        <Link
          to="/workflow"
          className="mb-5 inline-flex items-center gap-1.5 text-[12px] font-medium text-muted hover:text-ink"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          All workflows
        </Link>
        <EmptyState
          icon={FolderX}
          title="No stage records"
          description="This run does not contain any workflow stages."
        />
      </div>
    )
  }

  return (
    <div>
      <Link
        to="/workflow"
        className="mb-5 inline-flex items-center gap-1.5 text-[12px] font-medium text-muted hover:text-ink"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
        All workflows
      </Link>

      <RunHeader
        run={run}
        projectName={projectQuery.data?.name ?? null}
        actions={
          <>
            <Link
              to={`/architecture?project=${run.project_id}&run=${run.id}`}
              className={buttonClasses('secondary', 'sm')}
            >
              <Network className="h-4 w-4" aria-hidden="true" />
              Diagrams
            </Link>
            <RunActions
              run={run}
              backgroundPending={backgroundPending}
              onResumeRequested={() => runQuery.beginPolling('resume')}
              onCheckStatus={checkPendingStatus}
              checkingStatus={
                runQuery.isFetching ||
                eventsQuery.isFetching ||
                resultsQuery.isFetching
              }
            />
          </>
        }
      />

      <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Stage timeline</CardTitle>
              <CardDescription>
                Seven ordered stages with their persisted status and approval state.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <StageTimeline
                stages={stages}
                selectedStageKey={activeStageKey}
                onSelect={setSelectedStageKey}
              />
            </CardContent>
          </Card>

          {eventsQuery.isLoading ? (
            <Card>
              <CardHeader>
                <CardTitle>Events</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-2">
                  <Skeleton className="h-8 w-full" />
                  <Skeleton className="h-8 w-full" />
                  <Skeleton className="h-8 w-full" />
                </div>
              </CardContent>
            </Card>
          ) : eventsQuery.isError && !eventsQuery.data ? (
            <Card>
              <CardHeader>
                <CardTitle>Events</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="flex items-center gap-2 text-[12px] text-danger">
                  <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                  Could not load workflow events.
                </p>
                <Button
                  variant="secondary"
                  size="sm"
                  className="mt-3"
                  onClick={() => void eventsQuery.refetch()}
                >
                  Retry
                </Button>
              </CardContent>
            </Card>
          ) : (
            <RunEvents
              events={events}
              total={totalEvents}
              loadingMore={eventsQuery.isFetching && events.length > 0}
              canLoadMore={canLoadMore}
              onLoadMore={() =>
                setEventsLimit((limit) => Math.min(200, limit + 50))
              }
            />
          )}
        </div>

        <div className="space-y-4">
          <StagePanel
            key={stage.stage_key}
            run={run}
            stage={stage}
            result={result}
            resultsLoading={resultsQuery.isLoading}
            resultsError={resultsQuery.isError && !resultsQuery.data}
            onRetryResults={() => void resultsQuery.refetch()}
            captureBaseline={runQuery.capturePollingBaseline}
            claimStageAction={stageActionGuard.claim}
            releaseStageAction={stageActionGuard.release}
            locksAvailable={stageActionGuard.locksAvailable}
            ensureEventWatermark={ensureEventWatermark}
            pendingAction={pendingActions.find(
              (action) => action.stageKey === stage.stage_key,
            )}
            onCheckStatus={checkPendingStatus}
            checkingStatus={
              runQuery.isFetching ||
              eventsQuery.isFetching ||
              resultsQuery.isFetching
            }
            onActionQueued={(baseline) =>
              runQuery.beginPolling('background', baseline)
            }
          />
          {knowledgeQuery.data ? (
            <KnowledgeSnapshotCard knowledge={knowledgeQuery.data} />
          ) : null}
          <RunUsageCard usage={run.usage} />
        </div>
      </div>
    </div>
  )
}
