import { useCallback, useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { QueryClient } from '@tanstack/react-query'

import { queryKeys } from '@/api/queryKeys'
import * as runsApi from '@/api/runs'
import { getStatisticsOverview } from '@/api/statistics'
import type {
  RunDetail,
  RunStartInput,
  RunStatus,
} from '@/api/types'
import {
  captureRunPollingBaseline,
  runSignature,
  shouldPollRun,
  type PollingBaseline,
  type PollingMode,
} from './runPolling'

const ACTIVE_RUN_STATUSES: RunStatus[] = [
  'PENDING',
  'RUNNING',
  'PAUSED',
  'NEEDS_REVIEW',
]

export function isActiveRunStatus(status: string | undefined): boolean {
  return status !== undefined && ACTIVE_RUN_STATUSES.includes(status as RunStatus)
}

function invalidateRun(queryClient: QueryClient, runId: string) {
  void queryClient.invalidateQueries({ queryKey: ['runs', runId] })
}

function invalidateProject(queryClient: QueryClient, projectId: string) {
  void queryClient.invalidateQueries({ queryKey: queryKeys.projects })
  void queryClient.invalidateQueries({ queryKey: queryKeys.project(projectId) })
  void queryClient.invalidateQueries({
    queryKey: queryKeys.projectRuns(projectId),
  })
  void queryClient.invalidateQueries({ queryKey: queryKeys.statistics })
}

export function useWorkflowOverview() {
  return useQuery({
    queryKey: queryKeys.statisticsOverview('all'),
    queryFn: () => getStatisticsOverview('all'),
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  })
}

export function useRun(
  runId: string | undefined,
  options: {
    backgroundPending?: boolean
    backgroundDeadline?: number
  } = {},
) {
  const queryClient = useQueryClient()
  const pollingUntil = useRef(0)
  const pollingMode = useRef<PollingMode>('resume')
  const baseline = useRef<PollingBaseline>(captureRunPollingBaseline(undefined))
  const capturePollingBaseline = useCallback(() => {
    const key = queryKeys.run(runId ?? '')
    const cached = queryClient.getQueryData<RunDetail>(key)
    return captureRunPollingBaseline(cached)
  }, [queryClient, runId])
  const beginPolling = useCallback(
    (mode: PollingMode = 'resume', providedBaseline?: PollingBaseline) => {
      pollingMode.current = mode
      pollingUntil.current =
        Date.now() + (mode === 'background' ? 10 * 60_000 : 30_000)
      // Capture before invalidating so the first refetch cannot become the
      // baseline for background edit/regenerate polling.
      baseline.current = providedBaseline ?? capturePollingBaseline()
      if (runId) {
        // Only the run detail query is refreshed here. Results/stage detail are
        // intentionally invalidated after the backend completion signal.
        void queryClient.invalidateQueries({
          queryKey: queryKeys.run(runId),
          exact: true,
        })
      }
    },
    [capturePollingBaseline, queryClient, runId],
  )

  const query = useQuery({
    queryKey: queryKeys.run(runId ?? ''),
    queryFn: () => runsApi.getRun(runId as string),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const data = query.state.data
      const shouldPoll = shouldPollRun({
        status: data?.status,
        pauseReason: data?.pause_reason,
        mode: pollingMode.current,
        currentSignature: data ? runSignature(data) : null,
        baselineSignature: baseline.current.signature,
        backgroundPending: options.backgroundPending,
        backgroundDeadline: options.backgroundDeadline,
        pollingUntil: pollingUntil.current,
        now: Date.now(),
      })
      return shouldPoll ? 3000 : false
    },
  })

  const endPolling = useCallback(() => {
    pollingUntil.current = 0
    pollingMode.current = 'resume'
  }, [])

  return { ...query, beginPolling, capturePollingBaseline, endPolling }
}

export function useRunResults(
  runId: string | undefined,
  isPolling: boolean,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.runResults(runId ?? ''),
    queryFn: () => runsApi.getRunResults(runId as string),
    enabled: Boolean(runId) && enabled,
    refetchInterval: isPolling ? 5000 : false,
  })
}

export function useRunKnowledge(runId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.runKnowledge(runId ?? ''),
    queryFn: () => runsApi.getRunKnowledge(runId as string),
    enabled: Boolean(runId) && enabled,
  })
}

export function useRunEvents(
  runId: string | undefined,
  limit: number,
  offset: number,
  isPolling: boolean,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.runEvents(runId ?? '', limit, offset),
    queryFn: () => runsApi.getRunEvents(runId as string, { limit, offset }),
    enabled: Boolean(runId) && enabled,
    refetchInterval: isPolling ? 5000 : false,
  })
}

export function useStageDetail(
  runId: string | undefined,
  stageKey: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.runStage(runId ?? '', stageKey ?? ''),
    queryFn: () => runsApi.getStage(runId as string, stageKey as string),
    enabled: Boolean(runId && stageKey && enabled),
  })
}

export function useSubstageHistory(
  runId: string | undefined,
  stageKey: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.runSubstages(runId ?? '', stageKey ?? ''),
    queryFn: () => runsApi.listSubstages(runId as string, stageKey as string),
    enabled: Boolean(runId && stageKey && enabled),
  })
}

export function useSubstageDetail(
  runId: string | undefined,
  stageKey: string | undefined,
  attempt:
    | {
        substageKey: string
        revision: number
        attemptNumber: number
      }
    | null,
) {
  return useQuery({
    queryKey: queryKeys.runSubstage(
      runId ?? '',
      stageKey ?? '',
      attempt?.substageKey ?? '',
      attempt?.revision,
      attempt?.attemptNumber,
    ),
    queryFn: () =>
      runsApi.getSubstage(
        runId as string,
        stageKey as string,
        attempt?.substageKey as string,
        {
          revision: attempt?.revision,
          attempt: attempt?.attemptNumber,
        },
      ),
    enabled: Boolean(runId && stageKey && attempt),
  })
}

export function useStartRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      projectId,
      payload,
      idempotencyKey,
    }: {
      projectId: string
      payload: RunStartInput
      idempotencyKey: string
    }) => runsApi.startRun(projectId, payload, idempotencyKey),
    onSuccess: (_response, { projectId }) => {
      invalidateProject(queryClient, projectId)
    },
  })
}

export function useResumeRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ runId }: { runId: string; projectId: string }) =>
      runsApi.resumeRun(runId),
    onSuccess: (_response, { runId, projectId }) => {
      invalidateRun(queryClient, runId)
      invalidateProject(queryClient, projectId)
    },
  })
}

export function useCancelRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ runId }: { runId: string; projectId: string }) =>
      runsApi.cancelRun(runId),
    onSuccess: (_response, { runId, projectId }) => {
      invalidateRun(queryClient, runId)
      invalidateProject(queryClient, projectId)
    },
  })
}

export function useApproveStage() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      runId,
      stageKey,
      comment,
    }: {
      runId: string
      projectId: string
      stageKey: string
      comment?: string
    }) => runsApi.approveStage(runId, stageKey, comment),
    onSuccess: (_response, { runId, projectId }) => {
      invalidateRun(queryClient, runId)
      invalidateProject(queryClient, projectId)
    },
  })
}

export function useRejectStage() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      runId,
      stageKey,
      comment,
    }: {
      runId: string
      projectId: string
      stageKey: string
      comment: string
    }) => runsApi.rejectStage(runId, stageKey, comment),
    onSuccess: (_response, { runId, projectId }) => {
      invalidateRun(queryClient, runId)
      invalidateProject(queryClient, projectId)
    },
  })
}

export function useEditStageResult() {
  return useMutation({
    mutationFn: ({
      runId,
      stageKey,
      payload,
      comment,
    }: {
      runId: string
      projectId: string
      stageKey: string
      payload: Record<string, unknown>
      comment?: string
    }) => runsApi.editStageResult(runId, stageKey, { payload, comment }),
  })
}

export function useRegenerateStage() {
  return useMutation({
    mutationFn: ({
      runId,
      stageKey,
    }: {
      runId: string
      projectId: string
      stageKey: string
    }) => runsApi.regenerateStage(runId, stageKey),
  })
}
