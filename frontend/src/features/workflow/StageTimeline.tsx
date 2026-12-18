import type { RunStageSummary } from '@/api/types'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { cn } from '@/lib/cn'
import { formatRelativeTime } from '@/lib/format'
import { stageLabel } from '@/lib/stages'

type StageTimelineProps = {
  stages: RunStageSummary[]
  selectedStageKey: string | null
  onSelect: (stageKey: string) => void
}

export function StageTimeline({
  stages,
  selectedStageKey,
  onSelect,
}: StageTimelineProps) {
  if (stages.length === 0) {
    return (
      <p className="text-[12px] text-muted">
        This run has no stage records.
      </p>
    )
  }

  return (
    <ol className="space-y-2">
      {stages.map((stage, index) => {
        const selected = stage.stage_key === selectedStageKey
        const active = stage.status === 'RUNNING'
        return (
          <li key={stage.stage_key}>
            <button
              type="button"
              aria-pressed={selected}
              onClick={() => onSelect(stage.stage_key)}
              className={cn(
                'flex w-full items-start gap-3 rounded-[12px] border px-3.5 py-3 text-left transition-colors',
                selected
                  ? 'border-primary/35 bg-primary-50/40'
                  : 'border-line hover:border-primary/25 hover:bg-surface-muted',
                active && !selected ? 'border-info/25' : '',
              )}
            >
              <span
                className={cn(
                  'grid h-7 w-7 shrink-0 place-items-center rounded-full text-[11px] font-semibold tabular-nums',
                  selected
                    ? 'bg-primary text-white'
                    : 'bg-surface-muted text-muted',
                )}
              >
                {String(index + 1).padStart(2, '0')}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex flex-wrap items-center gap-2">
                  <span className="text-[13px] font-medium text-ink">
                    {stageLabel(stage.stage_key)}
                  </span>
                  <StatusBadge status={stage.status} />
                  {stage.approval_status !== 'NOT_REQUIRED' ? (
                    <StatusBadge status={stage.approval_status} />
                  ) : null}
                </span>
                <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-muted">
                  <span>
                    {stage.substages_completed}/{stage.substages_total} substages
                  </span>
                  {stage.version !== null ? <span>v{stage.version}</span> : null}
                  {stage.completed_at ? (
                    <span title={stage.completed_at}>
                      completed {formatRelativeTime(stage.completed_at)}
                    </span>
                  ) : stage.started_at ? (
                    <span title={stage.started_at}>
                      started {formatRelativeTime(stage.started_at)}
                    </span>
                  ) : (
                    <span>not started</span>
                  )}
                  {stage.substages_failed > 0 ? (
                    <Badge tone="danger">
                      {stage.substages_failed} failed
                    </Badge>
                  ) : null}
                </span>
              </span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}
