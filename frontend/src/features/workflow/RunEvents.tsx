import type { RunEvent } from '@/api/types'
import { Button } from '@/components/ui/Button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { eventLabel } from '@/lib/events'
import { formatRelativeTime } from '@/lib/format'
import { stageLabel } from '@/lib/stages'

function Metadata({ value }: { value: Record<string, unknown> }) {
  if (Object.keys(value).length === 0) return null
  return (
    <details className="mt-1">
      <summary className="cursor-pointer text-[10px] text-muted">
        Metadata
      </summary>
      <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words text-[10px] text-muted">
        {JSON.stringify(value, null, 2)}
      </pre>
    </details>
  )
}

export function RunEvents({
  events,
  total,
  loadingMore,
  canLoadMore,
  onLoadMore,
}: {
  events: RunEvent[]
  total: number
  loadingMore: boolean
  canLoadMore: boolean
  onLoadMore: () => void
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Events</CardTitle>
        <CardDescription>
          {events.length} of {total} persisted workflow events.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {events.length === 0 ? (
          <p className="text-[12px] text-muted">No events yet.</p>
        ) : (
          <ol className="space-y-3">
            {events.map((event) => (
              <li key={event.id} className="flex gap-3">
                <span
                  aria-hidden="true"
                  className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-primary/60"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <p className="text-[12px] font-medium text-ink">
                      {eventLabel(event.event_type)}
                    </p>
                    {event.stage_key ? (
                      <span className="text-[10px] text-muted">
                        {stageLabel(event.stage_key)}
                      </span>
                    ) : null}
                    <span className="text-[10px] text-muted">
                      {formatRelativeTime(event.created_at)}
                    </span>
                  </div>
                  {event.description && event.description !== event.stage_key ? (
                    <p className="mt-0.5 whitespace-pre-wrap text-[11px] leading-relaxed text-muted">
                      {event.description}
                    </p>
                  ) : null}
                  <Metadata value={event.metadata} />
                </div>
              </li>
            ))}
          </ol>
        )}
        {canLoadMore ? (
          <Button
            variant="secondary"
            size="sm"
            loading={loadingMore}
            className="mt-4"
            onClick={onLoadMore}
          >
            Load more
          </Button>
        ) : null}
      </CardContent>
    </Card>
  )
}
