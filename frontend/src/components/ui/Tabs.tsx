import type { KeyboardEvent } from 'react'
import { cn } from '@/lib/cn'

export type TabItem = {
  value: string
  label: string
  count?: number
}

type TabsProps = {
  items: TabItem[]
  value: string
  onChange: (value: string) => void
  ariaLabel?: string
  className?: string
}

export function Tabs({
  items,
  value,
  onChange,
  ariaLabel = 'Tabs',
  className,
}: TabsProps) {
  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const index = items.findIndex((item) => item.value === value)
    if (index === -1) return
    const nextIndex =
      event.key === 'ArrowRight'
        ? (index + 1) % items.length
        : (index - 1 + items.length) % items.length
    onChange(items[nextIndex].value)
    const buttons = event.currentTarget.querySelectorAll<HTMLButtonElement>(
      '[role="tab"]',
    )
    buttons[nextIndex]?.focus()
  }

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      onKeyDown={handleKeyDown}
      className={cn('flex items-center gap-5 border-b border-line', className)}
    >
      {items.map((item) => {
        const active = item.value === value
        return (
          <button
            key={item.value}
            type="button"
            role="tab"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(item.value)}
            className={cn(
              '-mb-px flex items-center gap-2 border-b-2 px-0.5 pb-3 text-[13px] font-medium transition-colors',
              active
                ? 'border-primary text-ink'
                : 'border-transparent text-muted hover:text-ink',
            )}
          >
            {item.label}
            {item.count !== undefined ? (
              <span className="rounded-full bg-[#F1F1F6] px-1.5 py-0.5 text-[10px] font-medium text-muted">
                {item.count}
              </span>
            ) : null}
          </button>
        )
      })}
    </div>
  )
}
