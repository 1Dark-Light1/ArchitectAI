import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FolderKanban,
  Plus,
  Workflow,
} from 'lucide-react'

import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { buttonClasses } from '@/components/ui/buttonStyles'
import { EmptyState } from '@/components/ui/EmptyState'
import { Skeleton } from '@/components/ui/Skeleton'
import { useAuth } from '@/features/auth/authContext'
import { ProjectFormModal } from '@/features/projects/ProjectFormModal'
import { formatNumber, formatPercent } from '@/lib/format'
import { ActiveRunsCard } from './ActiveRunsCard'
import { KpiCard } from './KpiCard'
import { RecentActivityCard } from './RecentActivityCard'
import { RecentRunsCard } from './RecentRunsCard'
import { useDashboardOverview } from './hooks'

export function DashboardPage() {
  const { user } = useAuth()
  const overview = useDashboardOverview()
  const [createOpen, setCreateOpen] = useState(false)

  const firstName = user?.first_name?.trim()

  if (overview.isLoading) {
    return (
      <div>
        <PageHeader
          title={firstName ? `Welcome back, ${firstName}` : 'Dashboard'}
          description="Workspace overview, active workflow runs and recent activity."
        />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-[118px] rounded-card" />
          ))}
        </div>
        <div className="mt-4 grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-64 rounded-card lg:col-span-2" />
          <Skeleton className="h-64 rounded-card" />
        </div>
      </div>
    )
  }

  if (overview.isError) {
    return (
      <div>
        <PageHeader
          title={firstName ? `Welcome back, ${firstName}` : 'Dashboard'}
          description="Workspace overview, active workflow runs and recent activity."
        />
        <EmptyState
          icon={AlertTriangle}
          title="Could not load dashboard"
          description={
            overview.error instanceof Error
              ? overview.error.message
              : 'The statistics API did not respond.'
          }
          action={
            <Button variant="secondary" onClick={() => void overview.refetch()}>
              Retry
            </Button>
          }
        />
      </div>
    )
  }

  const data = overview.data
  if (!data) return null

  const awaitingReview = data.active_runs.filter(
    (run) => run.status === 'NEEDS_REVIEW',
  ).length

  const continueRun = data.active_runs[0] ?? data.recent_runs[0]
  const continueHref = continueRun
    ? `/projects/${continueRun.project_id}`
    : '/projects'
  const continueLabel = continueRun ? 'Continue work' : 'Open projects'

  return (
    <div>
      <PageHeader
        title={firstName ? `Welcome back, ${firstName}` : 'Dashboard'}
        description="Workspace overview, active workflow runs and recent activity."
        actions={
          <div className="flex flex-wrap gap-2">
            {data.projects_total > 0 ? (
              <Link
                to={continueHref}
                className={buttonClasses('secondary', 'md')}
              >
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
                {continueLabel}
              </Link>
            ) : null}
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              New project
            </Button>
          </div>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Projects"
          value={formatNumber(data.projects_total)}
          hint={
            data.projects_total === 0
              ? 'No projects yet'
              : 'In your workspace'
          }
          icon={FolderKanban}
        />
        <KpiCard
          label="Workflow runs"
          value={formatNumber(data.runs.total)}
          hint={
            data.runs.total === 0
              ? 'No runs yet'
              : `${data.runs.completed} completed · ${data.runs.failed} failed`
          }
          icon={Workflow}
          tone="blue"
        />
        <KpiCard
          label="Active runs"
          value={formatNumber(data.runs.active)}
          hint={
            awaitingReview > 0
              ? `${awaitingReview} awaiting review`
              : data.runs.active === 0
                ? 'No active runs'
                : 'In progress'
          }
          icon={Workflow}
          tone="teal"
        />
        <KpiCard
          label="Success rate"
          value={formatPercent(data.runs.success_rate)}
          hint={
            data.runs.success_rate === null
              ? 'No finished runs yet'
              : `${data.runs.completed} completed · ${data.runs.failed} failed`
          }
          icon={CheckCircle2}
          tone="success"
        />
      </div>

      {data.projects_total === 0 ? (
        <div className="mt-6">
          <EmptyState
            icon={FolderKanban}
            title="Create your first project"
            description="Describe a software project and ArchitectAI will prepare the analysis, technology recommendations and architecture plan."
            action={
              <Button onClick={() => setCreateOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                New project
              </Button>
            }
          />
        </div>
      ) : (
        <div className="mt-6 grid gap-4 lg:grid-cols-3">
          <div className="space-y-4 lg:col-span-2">
            <ActiveRunsCard runs={data.active_runs} />
            <RecentRunsCard runs={data.recent_runs} />
          </div>
          <RecentActivityCard events={data.recent_events} />
        </div>
      )}

      {createOpen ? (
        <ProjectFormModal
          mode="create"
          onClose={() => setCreateOpen(false)}
        />
      ) : null}
    </div>
  )
}
