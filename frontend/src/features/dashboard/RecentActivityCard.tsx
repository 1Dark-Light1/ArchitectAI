import { Link } from 'react-router-dom'

import type { ActivityItem } from '@/api/types'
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

export function RecentActivityCard({ events }: { events: ActivityItem[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Recent activity</CardTitle>
        <CardDescription>Events recorded by the workflow engine.</CardDescription>
      </CardHeader>
      <CardContent>
        {events.length === 0 ? (
          <p className="py-2 text-[13px] text-muted">No activity yet.</p>
        ) : (
          <ol className="space-y-3">
            {events.map((event) => (
              <li key={event.id} className="flex gap-3">
                <span
                  aria-hidden="true"
                  className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-primary/60"
                />
                <div className="min-w-0 flex-1">
                  <p className="text-[12px] font-medium text-ink">
                    {eventLabel(event.event_type)}
                  </p>
                  <p className="mt-0.5 truncate text-[11px] text-muted">
                    <Link
                      to={`/workflow/${event.run_id}`}
                      className="hover:text-ink"
                    >
                      {event.project_name}
                    </Link>
                    {event.stage_key ? ` · ${stageLabel(event.stage_key)}` : ''}
                    {' · '}
                    {formatRelativeTime(event.created_at)}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  )
}
