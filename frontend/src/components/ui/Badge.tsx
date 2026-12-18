import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/cn'

export type BadgeTone =
  | 'neutral'
  | 'primary'
  | 'info'
  | 'success'
  | 'warning'
  | 'danger'

const tones: Record<BadgeTone, string> = {
  neutral: 'border-line bg-[#F4F4F8] text-muted',
  primary: 'border-primary/15 bg-primary-50 text-primary',
  info: 'border-info/15 bg-info-50 text-info',
  success: 'border-success/15 bg-success-50 text-success',
  warning: 'border-warning/20 bg-warning-50 text-warning',
  danger: 'border-danger/15 bg-danger-50 text-danger',
}

type BadgeProps = HTMLAttributes<HTMLSpanElement> & {
  tone?: BadgeTone
  dot?: boolean
}

export function Badge({
  tone = 'neutral',
  dot = false,
  className,
  children,
  ...props
}: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium',
        tones[tone],
        className,
      )}
      {...props}
    >
      {dot ? (
        <span
          aria-hidden="true"
          className={cn(
            'h-1.5 w-1.5 rounded-full bg-current',
            tone === 'info' && 'animate-pulse',
          )}
        />
      ) : null}
      {children}
    </span>
  )
}

const statusMap: Record<string, { tone: BadgeTone; label: string }> = {
  PENDING: { tone: 'neutral', label: 'Pending' },
  QUEUED: { tone: 'neutral', label: 'Queued' },
  RUNNING: { tone: 'info', label: 'Running' },
  COMPLETED: { tone: 'success', label: 'Completed' },
  FAILED: { tone: 'danger', label: 'Failed' },
  NEEDS_REVIEW: { tone: 'warning', label: 'Needs review' },
  INVALIDATED: { tone: 'neutral', label: 'Invalidated' },
  CANCELLED: { tone: 'neutral', label: 'Cancelled' },
  PAUSED: { tone: 'warning', label: 'Paused' },
  APPROVED: { tone: 'success', label: 'Approved' },
  REJECTED: { tone: 'danger', label: 'Rejected' },
  ACTIVE: { tone: 'success', label: 'Active' },
  ARCHIVED: { tone: 'neutral', label: 'Archived' },
  NOT_REQUIRED: { tone: 'neutral', label: 'No approval' },
  SKIPPED: { tone: 'neutral', label: 'Skipped' },
}

export function StatusBadge({
  status,
  className,
}: {
  status: string
  className?: string
}) {
  const entry = statusMap[status.toUpperCase()] ?? {
    tone: 'neutral' as const,
    label: status,
  }
  return (
    <Badge tone={entry.tone} dot className={className}>
      {entry.label}
    </Badge>
  )
}
