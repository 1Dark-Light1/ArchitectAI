import { AlertTriangle } from 'lucide-react'

import type { RunKnowledge } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { humanizeEnum } from '@/lib/format'

type Props = { knowledge: RunKnowledge }

export function KnowledgeSnapshotCard({ knowledge }: Props) {
  const active = knowledge.snapshots.find((item) => item.superseded_at === null)
  return (
    <Card>
      <CardHeader>
        <CardTitle>Knowledge snapshot</CardTitle>
        <CardDescription>
          The catalog context Technology Selection received. It is stored and
          reused, so the run can be reproduced.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {!active ? (
          <p className="text-[12px] text-muted">
            No snapshot is active yet. It is created when Technology Selection
            starts.
          </p>
        ) : (
          <div className="space-y-3 text-[12px]">
            <dl className="grid gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-[11px] text-muted">Mode</dt>
                <dd className="font-medium text-ink">
                  {humanizeEnum(active.mode)}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-muted">Algorithm</dt>
                <dd className="font-medium text-ink">
                  {active.algorithm_version}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-[11px] text-muted">SHA-256</dt>
                <dd className="break-all font-mono text-[11px] text-ink">
                  {active.content_sha256}
                </dd>
              </div>
            </dl>
            <p className="text-[11px] text-muted">
              {active.snapshot.entries.length} entries,{' '}
              {active.snapshot.relations.length} relations,{' '}
              {active.snapshot.coverage_gaps.length} coverage gaps
              {active.snapshot.truncated ? ', trimmed to fit the budget' : ''}
              {knowledge.snapshots.length > 1
                ? `, ${knowledge.snapshots.length - 1} earlier snapshot(s) kept`
                : ''}
              .
            </p>
            {active.snapshot.coverage_gaps.length > 0 ? (
              <ul className="space-y-1">
                {active.snapshot.coverage_gaps.map((gap, index) => (
                  <li
                    key={`${gap.category}-${gap.reason}-${index}`}
                    className="flex items-start gap-2 text-[11px] text-warning"
                  >
                    <AlertTriangle
                      className="mt-0.5 h-3.5 w-3.5 shrink-0"
                      aria-hidden="true"
                    />
                    <span>
                      {gap.category}: {humanizeEnum(gap.reason)}
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
            <ul className="flex flex-wrap gap-1.5" aria-label="Catalog entries">
              {active.snapshot.entries.map((entry) => (
                <li key={entry.slug}>
                  <Badge tone={entry.info_status === 'VERIFIED' ? 'success' : 'neutral'}>
                    {entry.name}
                    {entry.info_status !== 'VERIFIED'
                      ? ` (${entry.info_status.toLowerCase()})`
                      : ''}
                  </Badge>
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
