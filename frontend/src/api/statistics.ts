import { request } from './client'
import type { StatisticsOverview, StatisticsRange } from './types'

export async function getStatisticsOverview(
  range: StatisticsRange = 'all',
): Promise<StatisticsOverview> {
  return request<StatisticsOverview>(
    `/statistics/overview?range=${encodeURIComponent(range)}`,
  )
}
