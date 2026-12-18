import { Link } from 'react-router-dom'
import { Pencil, Trash2 } from 'lucide-react'

import type { Project } from '@/api/types'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Progress } from '@/components/ui/Progress'
import { formatDate, formatRelativeTime } from '@/lib/format'

type ProjectCardProps = {
  project: Project
  onEdit: (project: Project) => void
  onDelete: (project: Project) => void
}

export function ProjectCard({ project, onEdit, onDelete }: ProjectCardProps) {
  const latest = project.latest_run
  const runLabel = `${project.runs_count} ${
    project.runs_count === 1 ? 'run' : 'runs'
  }`

  return (
    <article className="group relative flex h-full flex-col rounded-card border border-line bg-surface shadow-card transition-colors hover:border-primary/30">
      <Link
        to={`/projects/${project.id}`}
        className="flex flex-1 flex-col rounded-card p-5"
      >
        <div className="flex items-start gap-3 pr-16">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-[12px] bg-primary-50 font-display text-[15px] font-bold text-primary">
            {project.name.slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0">
            <h2 className="truncate font-display text-[15px] font-bold text-ink">
              {project.name}
            </h2>
            <p className="mt-1 line-clamp-2 min-h-[34px] text-[12px] leading-relaxed text-muted">
              {project.description ?? 'No description provided.'}
            </p>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <StatusBadge status={project.status} />
          {latest ? (
            <>
              <span className="text-[11px] text-muted">Latest run</span>
              <StatusBadge status={latest.status} />
            </>
          ) : (
            <Badge tone="neutral">No runs yet</Badge>
          )}
        </div>

        {latest ? (
          <Progress
            className="mt-4"
            value={latest.progress_percent}
            label={`${latest.completed_stages} of ${latest.total_stages} stages`}
          />
        ) : null}

        <div className="mt-auto flex items-center justify-between gap-3 pt-4 text-[11px] text-muted">
          <span>{runLabel}</span>
          <span title={formatDate(project.updated_at)}>
            Updated {formatRelativeTime(project.updated_at)}
          </span>
        </div>
      </Link>

      <div className="absolute right-3 top-3 flex items-center gap-1">
        <button
          type="button"
          onClick={() => onEdit(project)}
          aria-label={`Edit ${project.name}`}
          title="Edit project"
          className="grid h-8 w-8 place-items-center rounded-full text-muted transition-colors hover:bg-surface-muted hover:text-primary"
        >
          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={() => onDelete(project)}
          aria-label={`Delete ${project.name}`}
          title="Delete project"
          className="grid h-8 w-8 place-items-center rounded-full text-muted transition-colors hover:bg-danger-50 hover:text-danger"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </article>
  )
}
