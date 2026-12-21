import { useQuery } from '@tanstack/react-query'

import { queryKeys } from '@/api/queryKeys'
import { getSystemInfo } from '@/api/system'

export function useSystemInfo() {
  return useQuery({
    queryKey: queryKeys.systemInfo,
    queryFn: getSystemInfo,
    staleTime: 5 * 60_000,
  })
}
