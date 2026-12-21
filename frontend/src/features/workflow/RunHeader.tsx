import type { ReactNode } from 'react'

import type { RunDetail } from '@/api/types'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Card, CardContent, CardHeader } from '@/components/ui/Card'
import { Progress } from '@/components/ui/Progress'
import { formatDateTime, humanizeEnum } from '@/lib/format'

function configValue(
  config: Record<string, unknown>,
  key: string,
): string | null {
  const value = config[key]
  return typeof value === 'string' && value ? value : null
}

export function RunHeader({
  run,
  projectName,
  actions,
}: {
  run: RunDetail
  projectName: string | null
  actions?: ReactNode
}) {
  const completed = run.stages.filter(
    (stage) => stage.status === 'COMPLETED',
  ).length
  const total = run.stages.length || 7
  const provider = configValue(run.config, 'provider')
  const model = configValue(run.config, 'model')

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-display text-[17px] font-bold text-ink">
                {projectName ?? 'Workflow run'}
              </h1>
              <Badge tone="neutral">Run {run.id.slice(0, 8)}</Badge>
            </div>
            <p className="mt-1 text-[11px] text-muted">
              Persisted workflow state. Completed results can be edited and
              rejected stages regenerated.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={run.status} />
            {run.pause_reason ? (
              <Badge tone="warning">{humanizeEnum(run.pause_reason)}</Badge>
            ) : null}
            {actions}
          </div>
        </div>
      </CardHeader>
      <CardContent>
        <Progress
          value={(completed / total) * 100}
          label={`${completed} of ${total} stages completed`}
        />
        <dl className="mt-4 grid gap-3 text-[12px] sm:grid-cols-2 xl:grid-cols-3">
          <div>
            <dt className="text-[11px] text-muted">Status</dt>
            <dd className="mt-0.5 font-medium text-ink">
              {humanizeEnum(run.status)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Approval mode</dt>
            <dd className="mt-0.5 font-medium text-ink">
              {humanizeEnum(run.approval_mode)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Retention mode</dt>
            <dd className="mt-0.5 font-medium text-ink">
              {humanizeEnum(run.retention_mode)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Knowledge base</dt>
            <dd className="mt-0.5 font-medium text-ink">
              {humanizeEnum(run.knowledge_mode ?? 'baseline')}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Created</dt>
            <dd className="mt-0.5 font-medium text-ink">
              {formatDateTime(run.created_at)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Started</dt>
            <dd className="mt-0.5 font-medium text-ink">
              {formatDateTime(run.started_at)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Completed</dt>
            <dd className="mt-0.5 font-medium text-ink">
              {formatDateTime(run.completed_at)}
            </dd>
          </div>
          {provider ? (
            <div>
              <dt className="text-[11px] text-muted">Provider</dt>
              <dd className="mt-0.5 font-medium text-ink">{provider}</dd>
            </div>
          ) : null}
          {model ? (
            <div>
              <dt className="text-[11px] text-muted">Model</dt>
              <dd className="mt-0.5 font-medium text-ink">{model}</dd>
            </div>
          ) : null}
        </dl>
        {run.error_message ? (
          <div
            role="alert"
            className="mt-4 rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger"
          >
            {run.error_message}
          </div>
        ) : null}
      </CardContent>
    </Card>
  )
}
