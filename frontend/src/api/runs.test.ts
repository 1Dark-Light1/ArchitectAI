import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  approveStage,
  cancelRun,
  editStageResult,
  getRun,
  getRunEvents,
  getRunResults,
  getStage,
  getSubstage,
  listSubstages,
  regenerateStage,
  rejectStage,
  resumeRun,
  startRun,
} from './runs'
import { resetClientForTests } from './client'

const fetchMock = vi.fn()

function response(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    text: async () => JSON.stringify(body),
  } as unknown as Response
}

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  resetClientForTests()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('workflow read API', () => {
  it('uses the exact run, results and stage paths', async () => {
    fetchMock
      .mockResolvedValueOnce(response({ id: 'run-1' }))
      .mockResolvedValueOnce(response({ run_id: 'run-1', stages: [] }))
      .mockResolvedValueOnce(response({ stage_key: 'PROJECT_ANALYSIS' }))

    await getRun('run-1')
    await getRunResults('run-1')
    await getStage('run-1', 'PROJECT_ANALYSIS')

    expect(String(fetchMock.mock.calls[0][0])).toContain('/runs/run-1')
    expect(String(fetchMock.mock.calls[1][0])).toContain('/runs/run-1/results')
    expect(String(fetchMock.mock.calls[2][0])).toContain(
      '/runs/run-1/stages/PROJECT_ANALYSIS',
    )
  })

  it('uses limit and offset for events', async () => {
    fetchMock.mockResolvedValueOnce(response({ run_id: 'run-1', total: 0, items: [] }))

    await getRunEvents('run-1', { limit: 50, offset: 100 })

    expect(String(fetchMock.mock.calls[0][0])).toContain(
      '/runs/run-1/events?limit=50&offset=100',
    )
  })

  it('uses include_raw and revision/attempt parameters for substages', async () => {
    fetchMock
      .mockResolvedValueOnce(response({ items: [] }))
      .mockResolvedValueOnce(response({ substage_key: 'ANALYSIS' }))

    await listSubstages('run-1', 'PROJECT_ANALYSIS', true)
    await getSubstage('run-1', 'PROJECT_ANALYSIS', 'ANALYSIS', {
      revision: 2,
      attempt: 3,
    })

    expect(String(fetchMock.mock.calls[0][0])).toContain(
      '/runs/run-1/stages/PROJECT_ANALYSIS/substages?include_raw=true',
    )
    expect(String(fetchMock.mock.calls[1][0])).toContain(
      '/runs/run-1/stages/PROJECT_ANALYSIS/substages/ANALYSIS?revision=2&attempt=3',
    )
  })

  it('uses the exact mutation endpoints and bodies', async () => {
    fetchMock
      .mockResolvedValueOnce(response({ run_id: 'run-1', status: 'PENDING' }))
      .mockResolvedValueOnce(response({ run_id: 'run-1', status: 'NEEDS_REVIEW' }))
      .mockResolvedValueOnce(response({ run_id: 'run-1', status: 'CANCELLED' }))
      .mockResolvedValueOnce(response({ approval_status: 'APPROVED' }))
      .mockResolvedValueOnce(response({ approval_status: 'REJECTED' }))

    await startRun('project-1', { approval_mode: 'MANUAL' }, 'idem-key-1')
    await resumeRun('run-1')
    await cancelRun('run-1')
    await approveStage('run-1', 'PROJECT_ANALYSIS', 'ok')
    await rejectStage('run-1', 'PROJECT_ANALYSIS', 'redo')

    expect(String(fetchMock.mock.calls[0][0])).toContain(
      '/projects/project-1/runs',
    )
    expect(JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body))).toEqual({
      approval_mode: 'MANUAL',
    })
    expect(String(fetchMock.mock.calls[1][0])).toContain('/runs/run-1/resume')
    expect(String(fetchMock.mock.calls[2][0])).toContain('/runs/run-1/cancel')
    expect(String(fetchMock.mock.calls[3][0])).toContain(
      '/runs/run-1/stages/PROJECT_ANALYSIS/approve',
    )
    expect(JSON.parse(String((fetchMock.mock.calls[3][1] as RequestInit).body))).toEqual({
      comment: 'ok',
    })
    expect(String(fetchMock.mock.calls[4][0])).toContain(
      '/runs/run-1/stages/PROJECT_ANALYSIS/reject',
    )
    expect(JSON.parse(String((fetchMock.mock.calls[4][1] as RequestInit).body))).toEqual({
      comment: 'redo',
    })
  })

  it('uses the exact edit and regenerate endpoints', async () => {
    fetchMock
      .mockResolvedValueOnce(response({ status: 'QUEUED' }))
      .mockResolvedValueOnce(response({ status: 'QUEUED' }))

    await editStageResult('run-1', 'PROJECT_ANALYSIS', {
      payload: { project_overview: 'Updated' },
      comment: 'fix',
    })
    await regenerateStage('run-1', 'PROJECT_ANALYSIS')

    expect(String(fetchMock.mock.calls[0][0])).toContain(
      '/runs/run-1/stages/PROJECT_ANALYSIS',
    )
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe('PATCH')
    expect(JSON.parse(String((fetchMock.mock.calls[0][1] as RequestInit).body))).toEqual({
      payload: { project_overview: 'Updated' },
      comment: 'fix',
    })
    expect(String(fetchMock.mock.calls[1][0])).toContain(
      '/runs/run-1/stages/PROJECT_ANALYSIS/regenerate',
    )
    expect((fetchMock.mock.calls[1][1] as RequestInit).method).toBe('POST')
  })
})
