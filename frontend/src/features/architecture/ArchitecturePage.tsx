import { Network } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { EmptyState } from '@/components/ui/EmptyState'

export function ArchitecturePage() {
  return (
    <div>
      <PageHeader
        title="Architecture"
        description="Interactive workspace for the generated architecture and database models."
      />
      <EmptyState
        icon={Network}
        title="Architecture canvas arrives in Phase 6"
        description="Components, connections and database entities will be rendered from real workflow results with React Flow. No invented components are shown."
      />
    </div>
  )
}
