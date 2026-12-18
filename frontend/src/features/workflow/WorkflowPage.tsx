import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowRight, FolderKanban, Plus, Workflow } from 'lucide-react'

import type { RunSummaryItem } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { buttonClasses } from '@/components/ui/buttonStyles'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Progress } from '@/components/ui/Progress'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatRelativeTime, humanizeEnum } from '@/lib/format'
import { stageLabel } from '@/lib/stages'
import { StartRunModal } from './StartRunModal'
import { useWorkflowOverview } from './hooks'

function ActiveRun({ run }: { run: RunSummaryItem }) {
  return (
    <Link
      to={`/workflow/${run.run_id}`}
      className="block rounded-[12px] border border-line p-3.5 transition-colors hover:border-primary/30 hover:bg-surface-muted"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-[13px] font-medium text-ink">
            {run.project_name}
          </p>
          <p className="mt-0.5 text-[11px] text-muted">
            {stageLabel(run.current_stage)}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <StatusBadge status={run.status} />
          <ArrowRight className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
        </div>
      </div>
      <Progress
        className="mt-3"
        value={(run.completed_stages / run.total_stages) * 100}
        label={`${run.completed_stages} of ${run.total_stages} stages`}
      />
      {run.pause_reason ? (
        <p className="mt-2 text-[11px] text-warning">
          {humanizeEnum(run.pause_reason)}
        </p>
      ) : null}
    </Link>
  )
}

function RecentRun({ run }: { run: RunSummaryItem }) {
  return (
    <Link
      to={`/workflow/${run.run_id}`}
      className="-mx-2 flex items-center justify-between gap-3 rounded-[10px] px-2 py-2.5 transition-colors hover:bg-surface-muted"
    >
      <div className="min-w-0">
        <p className="truncate text-[13px] font-medium text-ink">
          {run.project_name}
        </p>
        <p className="mt-0.5 text-[11px] text-muted">
          {run.completed_stages} of {run.total_stages} stages ·{' '}
          {formatRelativeTime(run.created_at)}
        </p>
      </div>
      <StatusBadge status={run.status} />
    </Link>
  )
}

export function WorkflowPage() {
  const overview = useWorkflowOverview()
  const [startOpen, setStartOpen] = useState(false)

  if (overview.isLoading) {
    return (
      <div>
        <PageHeader
          title="AI Workflow"
          description="Monitor persisted workflow runs and inspect their stage results."
        />
        <div className="space-y-4">
          <Skeleton className="h-48 rounded-card" />
          <Skeleton className="h-64 rounded-card" />
        </div>
      </div>
    )
  }

  if (overview.isError) {
    return (
      <div>
        <PageHeader
          title="AI Workflow"
          description="Monitor persisted workflow runs and inspect their stage results."
        />
        <EmptyState
          icon={AlertTriangle}
          title="Could not load workflows"
          description={
            overview.error instanceof Error
              ? overview.error.message
              : 'The statistics API did not respond.'
          }
          action={
            <Button
              variant="secondary"
              onClick={() => void overview.refetch()}
            >
              Retry
            </Button>
          }
        />
      </div>
    )
  }

  const data = overview.data
  if (!data) return null
  const activeRuns = data.active_runs
  const recentRuns = data.recent_runs

  return (
    <div>
      <PageHeader
        title="AI Workflow"
        description="Monitor persisted workflow runs and inspect their stage results, validation and events."
        actions={
          <div className="flex flex-wrap gap-2">
            {data.projects_total > 0 ? (
              <Button onClick={() => setStartOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                Start run
              </Button>
            ) : null}
            <Link to="/projects" className={buttonClasses('secondary', 'md')}>
              <FolderKanban className="h-4 w-4" aria-hidden="true" />
              Browse projects
            </Link>
          </div>
        }
      />

      {data.projects_total === 0 || (activeRuns.length === 0 && recentRuns.length === 0) ? (
        <EmptyState
          icon={Workflow}
          title="No workflow runs yet"
          description="Workflow runs will appear here after they are started from a project."
          action={
            data.projects_total > 0 ? (
              <Button onClick={() => setStartOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                Start run
              </Button>
            ) : (
              <Link to="/projects" className={buttonClasses('secondary', 'md')}>
                Browse projects
              </Link>
            )
          }
        />
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle>Active workflows</CardTitle>
                <Badge tone={activeRuns.length > 0 ? 'info' : 'neutral'}>
                  {activeRuns.length} active
                </Badge>
              </div>
              <CardDescription>
                Runs that are pending, running, paused or awaiting review.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {activeRuns.length === 0 ? (
                <p className="py-2 text-[12px] text-muted">
                  No active workflow runs right now.
                </p>
              ) : (
                <div className="space-y-2">
                  {activeRuns.map((run) => (
                    <ActiveRun key={run.run_id} run={run} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Recent runs</CardTitle>
              <CardDescription>
                Latest persisted runs across your projects.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {recentRuns.length === 0 ? (
                <p className="py-2 text-[12px] text-muted">
                  No recent workflow runs.
                </p>
              ) : (
                <div className="divide-y divide-line">
                  {recentRuns.map((run) => (
                    <RecentRun key={run.run_id} run={run} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {startOpen ? (
        <StartRunModal onClose={() => setStartOpen(false)} />
      ) : null}
    </div>
  )
}
