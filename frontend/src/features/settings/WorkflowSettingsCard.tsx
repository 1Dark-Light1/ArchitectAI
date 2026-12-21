import type { ReactNode } from 'react'

import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { Skeleton } from '@/components/ui/Skeleton'
import { humanizeEnum } from '@/lib/format'
import { useSystemInfo } from './useSystemInfo'

/** Read-only: these values come from the server's environment, not from a user setting. */
export function WorkflowSettingsCard() {
  const info = useSystemInfo()

  return (
    <Card>
      <CardHeader>
        <CardTitle>Workflow configuration</CardTitle>
        <CardDescription>
          Server settings that apply to every run. Approval mode can be changed per run when you
          start it.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {info.isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 5 }).map((_, index) => (
              <Skeleton key={index} className="h-6" />
            ))}
          </div>
        ) : info.isError || !info.data ? (
          <div role="alert" className="text-[12px] text-danger">
            Could not load the server configuration.{' '}
            <Button variant="ghost" size="sm" onClick={() => void info.refetch()}>
              Retry
            </Button>
          </div>
        ) : (
          <>
            <dl className="divide-y divide-line text-[12px]">
              <Row label="Default approval mode">
                <Badge tone="primary">{humanizeEnum(info.data.approval_mode_default)}</Badge>
              </Row>
              <Row label="LLM provider">
                {info.data.llm_provider} · {info.data.llm_model}
              </Row>
              <Row label="Environment">{info.data.environment}</Row>
              <Row label="API version">{info.data.version}</Row>
              <Row label="Database revision">{info.data.database_revision ?? '—'}</Row>
              <Row label="Session lifetime">
                {info.data.access_token_ttl_minutes} min access ·{' '}
                {info.data.refresh_token_ttl_days} days refresh
              </Row>
            </dl>
            <h3 className="mb-2 mt-4 text-[12px] font-semibold text-ink">
              Stages ({info.data.stages.length} ×{' '}
              {info.data.stages[0]?.substages.length ?? 0} substages)
            </h3>
            <ol className="space-y-1.5 text-[12px]">
              {info.data.stages.map((stage, index) => (
                <li key={stage.stage_key} className="flex items-start gap-2">
                  <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-primary-50 text-[10px] font-semibold text-primary">
                    {index + 1}
                  </span>
                  <span className="min-w-0">
                    <span className="font-medium text-ink">{stage.name}</span>
                    <span className="block text-[11px] text-muted">
                      {stage.substages.join(' → ')}
                    </span>
                  </span>
                </li>
              ))}
            </ol>
          </>
        )}
      </CardContent>
    </Card>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2.5">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right font-medium text-ink">{children}</dd>
    </div>
  )
}
