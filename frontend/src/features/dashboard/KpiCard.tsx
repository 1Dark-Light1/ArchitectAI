import type { LucideIcon } from 'lucide-react'

import { Card } from '@/components/ui/Card'
import { cn } from '@/lib/cn'

type KpiTone = 'primary' | 'blue' | 'teal' | 'success'

const toneClasses: Record<KpiTone, string> = {
  primary: 'bg-primary-50 text-primary',
  blue: 'bg-blue-50 text-blue',
  teal: 'bg-teal-50 text-teal',
  success: 'bg-success-50 text-success',
}

type KpiCardProps = {
  label: string
  value: string
  hint: string
  icon: LucideIcon
  tone?: KpiTone
}

export function KpiCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = 'primary',
}: KpiCardProps) {
  return (
    <Card className="p-5" aria-label={`${label}: ${value}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[11px] font-medium text-muted">{label}</p>
          <p className="mt-2 font-display text-[26px] font-bold leading-none tabular-nums text-ink">
            {value}
          </p>
          <p className="mt-2 text-[11px] text-muted">{hint}</p>
        </div>
        <span
          className={cn(
            'grid h-9 w-9 shrink-0 place-items-center rounded-[11px]',
            toneClasses[tone],
          )}
        >
          <Icon className="h-4 w-4" aria-hidden="true" />
        </span>
      </div>
    </Card>
  )
}
