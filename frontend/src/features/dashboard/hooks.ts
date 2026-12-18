import { useQuery } from '@tanstack/react-query'

import { queryKeys } from '@/api/queryKeys'
import { getStatisticsOverview } from '@/api/statistics'

export function useDashboardOverview() {
  return useQuery({
    queryKey: queryKeys.statisticsOverview('all'),
    queryFn: () => getStatisticsOverview('all'),
  })
}
