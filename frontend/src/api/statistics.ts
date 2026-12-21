import { request } from './client'
import type {
  StatisticsModels,
  StatisticsOverview,
  StatisticsRange,
  StatisticsStages,
  StatisticsTimeseries,
} from './types'

function rangeQuery(range: StatisticsRange): string {
  return `?range=${encodeURIComponent(range)}`
}

export async function getStatisticsOverview(
  range: StatisticsRange = 'all',
): Promise<StatisticsOverview> {
  return request<StatisticsOverview>(`/statistics/overview${rangeQuery(range)}`)
}

export async function getStatisticsTimeseries(
  range: StatisticsRange,
): Promise<StatisticsTimeseries> {
  return request<StatisticsTimeseries>(`/statistics/timeseries${rangeQuery(range)}`)
}

export async function getStatisticsStages(
  range: StatisticsRange,
): Promise<StatisticsStages> {
  return request<StatisticsStages>(`/statistics/stages${rangeQuery(range)}`)
}

export async function getStatisticsModels(
  range: StatisticsRange,
): Promise<StatisticsModels> {
  return request<StatisticsModels>(`/statistics/models${rangeQuery(range)}`)
}
