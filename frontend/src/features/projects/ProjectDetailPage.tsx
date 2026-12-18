import { useState } from 'react'
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, ArrowRight, FolderX, Pencil, Play, Trash2 } from 'lucide-react'

import { ApiError } from '@/api/errors'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { buttonClasses } from '@/components/ui/buttonStyles'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Progress } from '@/components/ui/Progress'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatDateTime, humanizeEnum } from '@/lib/format'
import { stageLabel, TOTAL_STAGES } from '@/lib/stages'
import { isActiveRunStatus } from '@/features/workflow/hooks'
import { StartRunModal } from '@/features/workflow/StartRunModal'
import { DeleteProjectDialog } from './DeleteProjectDialog'
import { ProjectFormModal } from './ProjectFormModal'
import { useProject, useProjectRuns } from './hooks'

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const navigate = useNavigate()
  const projectQuery = useProject(projectId)
  const runsQuery = useProjectRuns(projectId)
  const [editOpen, setEditOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [runOpen, setRunOpen] = useState(false)

  if (!projectId) {
    return <Navigate to="/projects" replace />
  }

  if (projectQuery.isLoading) {
    return (
      <div>
        <Skeleton className="h-4 w-24" />
        <Skeleton className="mt-5 h-8 w-1/2" />
        <Skeleton className="mt-3 h-4 w-1/3" />
        <Skeleton className="mt-6 h-32 w-full" />
        <Skeleton className="mt-4 h-48 w-full" />
      </div>
    )
  }

  if (projectQuery.isError) {
    const notFound =
      projectQuery.error instanceof ApiError && projectQuery.error.status === 404
    return (
      <div>
        <Link
          to="/projects"
          className="mb-5 inline-flex items-center gap-1.5 text-[12px] font-medium text-muted hover:text-ink"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          All projects
        </Link>
        {notFound ? (
          <EmptyState
            icon={FolderX}
            title="Project not found"
            description="This project does not exist or is no longer available."
            action={
              <Link to="/projects" className={buttonClasses('secondary', 'md')}>
                Back to projects
              </Link>
            }
          />
        ) : (
          <EmptyState
            icon={AlertTriangle}
            title="Could not load project"
            description={
              projectQuery.error instanceof Error
                ? projectQuery.error.message
                : 'The projects API did not respond.'
            }
            action={
              <Button
                variant="secondary"
                onClick={() => void projectQuery.refetch()}
              >
                Retry
              </Button>
            }
          />
        )}
      </div>
    )
  }

  const project = projectQuery.data
  if (!project) return null
  const latest = project.latest_run
  const runs = runsQuery.data ?? []

  return (
    <div>
      <Link
        to="/projects"
        className="mb-5 inline-flex items-center gap-1.5 text-[12px] font-medium text-muted hover:text-ink"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
        All projects
      </Link>

      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display text-[26px] font-bold leading-tight text-ink sm:text-[30px]">
              {project.name}
            </h1>
            <StatusBadge status={project.status} />
          </div>
          <p className="mt-1.5 max-w-2xl text-[13px] leading-relaxed text-muted">
            {project.description ?? 'No description provided.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {latest && isActiveRunStatus(latest.status) ? (
            <Link
              to={`/workflow/${latest.run_id}`}
              className={buttonClasses('primary', 'md')}
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              Open active run
            </Link>
          ) : (
            <Button onClick={() => setRunOpen(true)}>
              <Play className="h-4 w-4" aria-hidden="true" />
              Start run
            </Button>
          )}
          <Button variant="secondary" onClick={() => setEditOpen(true)}>
            <Pencil className="h-4 w-4" aria-hidden="true" />
            Edit
          </Button>
          <Button variant="danger" onClick={() => setDeleteOpen(true)}>
            <Trash2 className="h-4 w-4" aria-hidden="true" />
            Delete
          </Button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Latest run</CardTitle>
            <CardDescription>
              Current state of the most recent workflow run.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {latest ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={latest.status} />
                  <Badge tone="neutral">
                    {latest.completed_stages} of {latest.total_stages} stages
                  </Badge>
                  {latest.pause_reason ? (
                    <Badge tone="warning">
                      {humanizeEnum(latest.pause_reason)}
                    </Badge>
                  ) : null}
                </div>
                <Progress
                  value={latest.progress_percent}
                  label={`${latest.completed_stages} of ${latest.total_stages} stages completed`}
                />
                <Link
                  to={`/workflow/${latest.run_id}`}
                  className="inline-flex items-center gap-1.5 text-[12px] font-medium text-primary hover:text-primary-600"
                >
                  Open run timeline
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
                <dl className="grid gap-3 text-[12px] sm:grid-cols-2">
                  <div>
                    <dt className="text-muted">Current stage</dt>
                    <dd className="mt-0.5 font-medium text-ink">
                      {stageLabel(latest.current_stage)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted">Approval mode</dt>
                    <dd className="mt-0.5 font-medium text-ink">
                      {humanizeEnum(latest.approval_mode)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted">Created</dt>
                    <dd className="mt-0.5 font-medium text-ink">
                      {formatDateTime(latest.created_at)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted">Completed</dt>
                    <dd className="mt-0.5 font-medium text-ink">
                      {formatDateTime(latest.completed_at)}
                    </dd>
                  </div>
                </dl>
              </div>
            ) : (
              <p className="text-[13px] text-muted">
                No workflow runs yet. Runs will appear here when a workflow run
                is started.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Project details</CardTitle>
            <CardDescription>Metadata stored by the API.</CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="space-y-3 text-[12px]">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">Created</dt>
                <dd className="font-medium text-ink">
                  {formatDateTime(project.created_at)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">Updated</dt>
                <dd className="font-medium text-ink">
                  {formatDateTime(project.updated_at)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">Description version</dt>
                <dd className="font-medium text-ink">
                  {project.description_version ?? '—'}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-muted">Runs</dt>
                <dd className="font-medium text-ink">{project.runs_count}</dd>
              </div>
            </dl>
          </CardContent>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Run history</CardTitle>
          <CardDescription>
            {runsQuery.isLoading
              ? 'Loading runs…'
              : `${runs.length} ${runs.length === 1 ? 'run' : 'runs'} stored for this project.`}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {runsQuery.isLoading ? (
            <div className="space-y-3">
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
            </div>
          ) : runsQuery.isError ? (
            <div className="flex flex-col items-start gap-3">
              <p className="text-[12px] text-danger">
                Could not load the run history.
              </p>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void runsQuery.refetch()}
              >
                Retry
              </Button>
            </div>
          ) : runs.length === 0 ? (
            <p className="text-[13px] text-muted">
              No runs yet. A workflow run will appear here once it is started.
            </p>
          ) : (
            <div className="divide-y divide-line">
              {runs.map((run) => (
                <Link
                  key={run.id}
                  to={`/workflow/${run.id}`}
                  className="-mx-2 block rounded-[10px] px-2 py-3 transition-colors first:pt-0 last:pb-0 hover:bg-surface-muted"
                >
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge status={run.status} />
                      <span className="text-[11px] text-muted">
                        {run.completed_stages} / {TOTAL_STAGES} stages
                      </span>
                    </div>
                    <div className="text-[11px] text-muted">
                      Created {formatDateTime(run.created_at)}
                      {run.completed_at
                        ? ` · Completed ${formatDateTime(run.completed_at)}`
                        : ''}
                    </div>
                  </div>
                  {run.pause_reason ? (
                    <p className="mt-1 text-[11px] text-warning">
                      {humanizeEnum(run.pause_reason)}
                    </p>
                  ) : null}
                </Link>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {editOpen ? (
        <ProjectFormModal
          key={project.id}
          mode="edit"
          project={project}
          onClose={() => setEditOpen(false)}
        />
      ) : null}
      {runOpen ? (
        <StartRunModal project={project} onClose={() => setRunOpen(false)} />
      ) : null}
      {deleteOpen ? (
        <DeleteProjectDialog
          project={project}
          onClose={() => setDeleteOpen(false)}
          onDeleted={() => navigate('/projects', { replace: true })}
        />
      ) : null}
    </div>
  )
}
