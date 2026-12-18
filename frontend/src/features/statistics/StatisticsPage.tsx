import { BarChart3 } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { EmptyState } from '@/components/ui/EmptyState'

export function StatisticsPage() {
  return (
    <div>
      <PageHeader
        title="Statistics"
        description="Run history, token usage, cost and stage performance."
      />
      <EmptyState
        icon={BarChart3}
        title="Statistics arrives in Phase 7"
        description="Charts will use the aggregated Statistics API (Phase 2 backend add-on). Values remain zero for fake-provider runs; no synthetic financial data is generated."
      />
    </div>
  )
}
