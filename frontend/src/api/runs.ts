import { request } from './client'
import type {
  ApprovalResponse,
  CancelResponse,
  EditStageRequest,
  RunAcceptedResponse,
  RunDetail,
  RunEventList,
  RunKnowledge,
  RunResults,
  RunStartInput,
  StageAcceptedResponse,
  StageDetail,
  SubstageDetail,
  SubstageHistory,
} from './types'

function stagePath(runId: string, stageKey: string): string {
  return `/runs/${encodeURIComponent(runId)}/stages/${encodeURIComponent(stageKey)}`
}

export async function getRun(runId: string): Promise<RunDetail> {
  return request<RunDetail>(`/runs/${encodeURIComponent(runId)}`)
}

export async function getRunKnowledge(runId: string): Promise<RunKnowledge> {
  return request<RunKnowledge>(
    `/runs/${encodeURIComponent(runId)}/knowledge-snapshot`,
  )
}

export async function startRun(
  projectId: string,
  payload: RunStartInput,
  idempotencyKey: string,
): Promise<RunAcceptedResponse> {
  return request<RunAcceptedResponse>(
    `/projects/${encodeURIComponent(projectId)}/runs`,
    {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
    },
  )
}

export async function resumeRun(runId: string): Promise<RunAcceptedResponse> {
  return request<RunAcceptedResponse>(
    `/runs/${encodeURIComponent(runId)}/resume`,
    { method: 'POST' },
  )
}

export async function cancelRun(runId: string): Promise<CancelResponse> {
  return request<CancelResponse>(
    `/runs/${encodeURIComponent(runId)}/cancel`,
    { method: 'POST' },
  )
}

export async function approveStage(
  runId: string,
  stageKey: string,
  comment?: string,
): Promise<ApprovalResponse> {
  return request<ApprovalResponse>(
    `${stagePath(runId, stageKey)}/approve`,
    { method: 'POST', body: comment ? { comment } : {} },
  )
}

export async function rejectStage(
  runId: string,
  stageKey: string,
  comment: string,
): Promise<ApprovalResponse> {
  return request<ApprovalResponse>(
    `${stagePath(runId, stageKey)}/reject`,
    { method: 'POST', body: { comment } },
  )
}

export async function editStageResult(
  runId: string,
  stageKey: string,
  payload: EditStageRequest,
): Promise<StageAcceptedResponse> {
  return request<StageAcceptedResponse>(stagePath(runId, stageKey), {
    method: 'PATCH',
    body: payload,
  })
}

export async function regenerateStage(
  runId: string,
  stageKey: string,
): Promise<StageAcceptedResponse> {
  return request<StageAcceptedResponse>(
    `${stagePath(runId, stageKey)}/regenerate`,
    { method: 'POST' },
  )
}

export async function getRunResults(runId: string): Promise<RunResults> {
  return request<RunResults>(`/runs/${encodeURIComponent(runId)}/results`)
}

export async function getRunEvents(
  runId: string,
  params: { limit?: number; offset?: number } = {},
): Promise<RunEventList> {
  const query = new URLSearchParams()
  if (params.limit !== undefined) query.set('limit', String(params.limit))
  if (params.offset !== undefined) query.set('offset', String(params.offset))
  const suffix = query.toString()
  return request<RunEventList>(
    `/runs/${encodeURIComponent(runId)}/events${suffix ? `?${suffix}` : ''}`,
  )
}

export async function getStage(
  runId: string,
  stageKey: string,
): Promise<StageDetail> {
  return request<StageDetail>(stagePath(runId, stageKey))
}

export async function listSubstages(
  runId: string,
  stageKey: string,
  includeRaw = false,
): Promise<SubstageHistory> {
  const suffix = includeRaw ? '?include_raw=true' : ''
  return request<SubstageHistory>(
    `${stagePath(runId, stageKey)}/substages${suffix}`,
  )
}

export async function getSubstage(
  runId: string,
  stageKey: string,
  substageKey: string,
  params: { revision?: number; attempt?: number } = {},
): Promise<SubstageDetail> {
  const query = new URLSearchParams()
  if (params.revision !== undefined) {
    query.set('revision', String(params.revision))
  }
  if (params.attempt !== undefined) query.set('attempt', String(params.attempt))
  const suffix = query.toString()
  return request<SubstageDetail>(
    `${stagePath(runId, stageKey)}/substages/${encodeURIComponent(substageKey)}${suffix ? `?${suffix}` : ''}`,
  )
}
