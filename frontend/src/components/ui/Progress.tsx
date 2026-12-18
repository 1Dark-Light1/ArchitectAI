import { cn } from '@/lib/cn'

type ProgressTone = 'primary' | 'teal' | 'success'

const toneClasses: Record<ProgressTone, string> = {
  primary: 'bg-primary',
  teal: 'bg-teal',
  success: 'bg-success',
}

type ProgressProps = {
  value: number
  tone?: ProgressTone
  label?: string
  className?: string
}

export function Progress({ value, tone = 'primary', label, className }: ProgressProps) {
  const clamped = Math.min(100, Math.max(0, Math.round(value)))
  return (
    <div className={className}>
      {label ? (
        <div className="mb-1.5 flex items-center justify-between gap-3 text-[11px]">
          <span className="text-muted">{label}</span>
          <span className="font-medium tabular-nums text-ink">{clamped}%</span>
        </div>
      ) : null}
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={clamped}
        className="h-1.5 w-full overflow-hidden rounded-full bg-[#EEEEF4]"
      >
        <div
          className={cn(
            'h-full rounded-full transition-[width] duration-300',
            toneClasses[tone],
          )}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  )
}
