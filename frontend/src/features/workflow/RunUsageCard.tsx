import type { RunUsageSummary } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/Card'
import { formatNumber } from '@/lib/format'

export function RunUsageCard({ usage }: { usage: RunUsageSummary }) {
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Usage</CardTitle>
          <Badge tone="neutral">Estimated</Badge>
        </div>
        <CardDescription>
          Token and cost data persisted for this run.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-2 gap-3 text-[12px]">
          <div>
            <dt className="text-[11px] text-muted">Requests</dt>
            <dd className="mt-0.5 font-medium tabular-nums text-ink">
              {formatNumber(usage.requests)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Estimated cost</dt>
            <dd className="mt-0.5 font-medium tabular-nums text-ink">
              ${usage.estimated_cost_usd.toFixed(4)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Input tokens</dt>
            <dd className="mt-0.5 font-medium tabular-nums text-ink">
              {formatNumber(usage.input_tokens)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted">Output tokens</dt>
            <dd className="mt-0.5 font-medium tabular-nums text-ink">
              {formatNumber(usage.output_tokens)}
            </dd>
          </div>
        </dl>
      </CardContent>
    </Card>
  )
}
