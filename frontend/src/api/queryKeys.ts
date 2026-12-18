import type { StatisticsRange } from './types'

export const queryKeys = {
  projects: ['projects'] as const,
  project: (projectId: string) => ['projects', projectId] as const,
  projectRuns: (projectId: string) =>
    ['projects', projectId, 'runs'] as const,
  statistics: ['statistics'] as const,
  statisticsOverview: (range: StatisticsRange) =>
    ['statistics', 'overview', range] as const,
  run: (runId: string) => ['runs', runId] as const,
  runResults: (runId: string) => ['runs', runId, 'results'] as const,
  runEvents: (runId: string, limit: number, offset = 0) =>
    ['runs', runId, 'events', limit, offset] as const,
  runStage: (runId: string, stageKey: string) =>
    ['runs', runId, 'stages', stageKey] as const,
  runSubstages: (runId: string, stageKey: string) =>
    ['runs', runId, 'stages', stageKey, 'substages'] as const,
  runSubstage: (
    runId: string,
    stageKey: string,
    substageKey: string,
    revision?: number,
    attempt?: number,
  ) =>
    [
      'runs',
      runId,
      'stages',
      stageKey,
      'substages',
      substageKey,
      revision ?? null,
      attempt ?? null,
    ] as const,
}
