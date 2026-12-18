import { LibraryBig } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { EmptyState } from '@/components/ui/EmptyState'

export function KnowledgeBasePage() {
  return (
    <div>
      <PageHeader
        title="Knowledge Base"
        description="Structured technology catalog, compatibility and documentation."
      />
      <EmptyState
        icon={LibraryBig}
        title="Knowledge Base is not available in this build"
        description="The backend does not expose a Knowledge Base API or catalog yet: the database tables exist but are empty. No placeholder records are shown. The catalog will be added in a dedicated backend phase."
      />
    </div>
  )
}
