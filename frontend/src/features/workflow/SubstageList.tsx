import { AlertTriangle, History } from 'lucide-react'

import type { SubstageAttempt } from '@/api/types'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Skeleton } from '@/components/ui/Skeleton'
import { humanizeEnum } from '@/lib/format'
import { useSubstageHistory } from './hooks'

type SubstageListProps = {
  runId: string
  stageKey: string
  onSelect: (attempt: SubstageAttempt) => void
}

export function SubstageList({
  runId,
  stageKey,
  onSelect,
}: SubstageListProps) {
  const history = useSubstageHistory(runId, stageKey)

  if (history.isLoading) {
    return (
      <div className="space-y-2">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    )
  }

  if (history.isError) {
    return (
      <div className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-3">
        <p className="flex items-center gap-2 text-[12px] text-danger">
          <AlertTriangle className="h-4 w-4" aria-hidden="true" />
          Could not load substage attempts.
        </p>
        <Button
          variant="secondary"
          size="sm"
          className="mt-3"
          onClick={() => void history.refetch()}
        >
          Retry
        </Button>
      </div>
    )
  }

  const attempts = history.data?.items ?? []
  if (attempts.length === 0) {
    return (
      <div className="rounded-[12px] border border-dashed border-line bg-surface-muted/30 px-4 py-6 text-center">
        <History className="mx-auto h-5 w-5 text-muted" aria-hidden="true" />
        <p className="mt-2 text-[12px] font-medium text-ink">
          No substage attempts recorded.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-2">
      {attempts.map((attempt) => (
        <div
          key={`${attempt.substage_key}-${attempt.execution_revision}-${attempt.attempt_number}`}
          className="rounded-[12px] border border-line px-3.5 py-3"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-[12px] font-medium text-ink">
                  {humanizeEnum(attempt.substage_key)}
                </p>
                <StatusBadge status={attempt.status} />
                {attempt.is_current_revision ? (
                  <Badge tone="primary">Current revision</Badge>
                ) : null}
              </div>
              <p className="mt-1 text-[10px] text-muted">
                Revision {attempt.execution_revision} · Attempt{' '}
                {attempt.attempt_number}
                {attempt.duration_ms !== null
                  ? ` · ${(attempt.duration_ms / 1000).toFixed(2)} s`
                  : ''}
                {` · ${attempt.usage.requests} usage request(s)`}
              </p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => onSelect(attempt)}
            >
              View attempt
            </Button>
          </div>
          {attempt.error_message ? (
            <p className="mt-2 rounded-[8px] bg-danger-50 px-2.5 py-2 text-[11px] text-danger">
              {attempt.error_code ? `${attempt.error_code}: ` : ''}
              {attempt.error_message}
            </p>
          ) : null}
        </div>
      ))}
    </div>
  )
}
