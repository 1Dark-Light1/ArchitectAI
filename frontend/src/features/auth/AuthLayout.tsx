import type { ReactNode } from 'react'

type AuthLayoutProps = {
  title: string
  subtitle: string
  children: ReactNode
  footer?: ReactNode
}

export function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: AuthLayoutProps) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-[420px] rounded-[20px] border border-line bg-surface p-8 shadow-pop">
        <div className="flex items-center gap-3">
          <img
            src="/brand/architectai-mark.png"
            alt=""
            width={40}
            height={40}
            className="h-10 w-10 rounded-[12px] border border-line bg-white object-cover"
          />
          <div>
            <p className="font-display text-[16px] font-extrabold text-ink">
              ArchitectAI
            </p>
            <p className="text-[11px] text-muted">From idea to architecture</p>
          </div>
        </div>

        <h1 className="mt-7 font-display text-[24px] font-bold text-ink">
          {title}
        </h1>
        <p className="mt-1.5 text-[13px] leading-relaxed text-muted">{subtitle}</p>

        <div className="mt-6">{children}</div>
        {footer ? <div className="mt-5">{footer}</div> : null}
      </div>
    </div>
  )
}

export function AuthLoading() {
  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="flex items-center gap-3 rounded-[14px] border border-line bg-surface px-5 py-4 shadow-card">
        <img
          src="/brand/architectai-mark.png"
          alt=""
          width={28}
          height={28}
          className="h-7 w-7 rounded-[8px] border border-line bg-white object-cover"
        />
        <span className="text-[13px] text-muted">Preparing workspace…</span>
      </div>
    </div>
  )
}
