import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'

import type { RunSummaryItem } from '@/api/types'
import { StatusBadge } from '@/components/ui/Badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { Progress } from '@/components/ui/Progress'
import { humanizeEnum } from '@/lib/format'
import { stageLabel } from '@/lib/stages'

export function ActiveRunsCard({ runs }: { runs: RunSummaryItem[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Active workflows</CardTitle>
        <CardDescription>
          {runs.length === 0
            ? 'No workflow is currently running.'
            : `${runs.length} ${runs.length === 1 ? 'workflow is' : 'workflows are'} in progress.`}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {runs.length === 0 ? (
          <p className="py-2 text-[13px] text-muted">
            No active workflow runs right now.
          </p>
        ) : (
          <div className="space-y-2">
            {runs.map((run) => (
              <Link
                key={run.run_id}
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
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
