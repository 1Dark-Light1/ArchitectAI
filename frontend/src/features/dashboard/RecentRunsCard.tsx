import { Link } from 'react-router-dom'

import type { RunSummaryItem } from '@/api/types'
import { StatusBadge } from '@/components/ui/Badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { formatRelativeTime } from '@/lib/format'

export function RecentRunsCard({ runs }: { runs: RunSummaryItem[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Recent runs</CardTitle>
        <CardDescription>Latest workflow activity across projects.</CardDescription>
      </CardHeader>
      <CardContent>
        {runs.length === 0 ? (
          <p className="py-2 text-[13px] text-muted">No workflow runs yet.</p>
        ) : (
          <div className="divide-y divide-line">
            {runs.map((run) => (
              <Link
                key={run.run_id}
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
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
