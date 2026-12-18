import { cn } from '@/lib/cn'

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'
export type ButtonSize = 'sm' | 'md'

const base =
  'inline-flex select-none items-center justify-center gap-2 rounded-[10px] font-medium transition-colors duration-150 focus-visible:outline-none disabled:pointer-events-none disabled:opacity-50'

const variants: Record<ButtonVariant, string> = {
  primary:
    'bg-primary text-white shadow-[0_2px_10px_rgba(118,82,200,0.24)] hover:bg-primary-600',
  secondary: 'border border-line bg-surface text-ink hover:bg-surface-muted',
  ghost: 'text-muted hover:bg-[#F4F4F8] hover:text-ink',
  danger: 'border border-danger/20 bg-danger-50 text-danger hover:bg-danger/10',
}

const sizes: Record<ButtonSize, string> = {
  sm: 'h-9 px-3 text-[13px]',
  md: 'h-10 px-4 text-[13px]',
}

export function buttonClasses(
  variant: ButtonVariant = 'primary',
  size: ButtonSize = 'md',
  className?: string,
) {
  return cn(base, variants[variant], sizes[size], className)
}
