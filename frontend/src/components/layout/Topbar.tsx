import { Link, useLocation } from 'react-router-dom'
import { ExternalLink, Menu } from 'lucide-react'
import { useAuth } from '@/features/auth/authContext'
import { navItems } from '@/lib/navigation'

const API_DOCS_URL = 'http://127.0.0.1:8000/docs'

function currentLabel(pathname: string): string {
  if (pathname === '/') return 'Dashboard'
  if (pathname.startsWith('/design-system')) return 'Design system'
  const match = navItems
    .filter((item) => item.to !== '/')
    .find((item) => pathname.startsWith(item.to))
  return match?.label ?? 'Workspace'
}

function initials(firstName?: string | null, lastName?: string | null, email?: string) {
  const name = [firstName, lastName].filter(Boolean).join(' ')
  if (name) {
    return name
      .split(' ')
      .map((part) => part[0])
      .slice(0, 2)
      .join('')
      .toUpperCase()
  }
  return (email?.[0] ?? 'U').toUpperCase()
}

export function Topbar({ onOpenNav }: { onOpenNav: () => void }) {
  const { pathname } = useLocation()
  const { user } = useAuth()
  const label = currentLabel(pathname)

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-surface/90 px-4 backdrop-blur sm:px-7 lg:px-10">
      <button
        type="button"
        onClick={onOpenNav}
        aria-label="Open navigation"
        className="grid h-9 w-9 place-items-center rounded-[10px] border border-line text-muted transition-colors hover:bg-surface-muted hover:text-ink lg:hidden"
      >
        <Menu className="h-4 w-4" aria-hidden="true" />
      </button>

      <nav aria-label="Breadcrumb" className="min-w-0">
        <ol className="flex items-center gap-2 text-[12px]">
          <li className="shrink-0 text-muted">Workspace</li>
          <li aria-hidden="true" className="text-muted/50">
            /
          </li>
          <li aria-current="page" className="truncate font-medium text-ink">
            {label}
          </li>
        </ol>
      </nav>

      <div className="ml-auto flex items-center gap-2">
        <a
          href={API_DOCS_URL}
          target="_blank"
          rel="noreferrer"
          className="hidden items-center gap-1.5 rounded-[10px] px-3 py-2 text-[12px] font-medium text-muted transition-colors hover:bg-[#F5F5F9] hover:text-ink sm:inline-flex"
        >
          API docs
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
        </a>
        <Link
          to="/settings"
          aria-label="Account settings"
          title={user?.email ?? 'Account settings'}
          className="grid h-9 w-9 place-items-center rounded-full bg-primary-50 text-[11px] font-semibold text-primary transition-colors hover:bg-primary/10"
        >
          {initials(user?.first_name, user?.last_name, user?.email)}
        </Link>
      </div>
    </header>
  )
}
