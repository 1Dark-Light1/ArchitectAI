import { Link, NavLink } from 'react-router-dom'
import { LogOut, UserRound } from 'lucide-react'
import { navGroups } from '@/lib/navigation'
import { useAuth } from '@/features/auth/authContext'
import { cn } from '@/lib/cn'

type SidebarProps = {
  open: boolean
  onClose: () => void
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const { user, logout } = useAuth()
  const fullName =
    [user?.first_name, user?.last_name].filter(Boolean).join(' ') ||
    user?.email ||
    'Account'
  const role = user?.roles?.includes('ADMIN') ? 'Administrator' : 'Member'

  return (
    <>
      {open ? (
        <button
          type="button"
          aria-label="Close navigation"
          onClick={onClose}
          className="fixed inset-0 z-30 bg-ink/30 backdrop-blur-[2px] lg:hidden"
        />
      ) : null}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-40 flex w-[272px] flex-col border-r border-line bg-surface-muted transition-transform duration-200 lg:static lg:z-auto lg:w-[248px] lg:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="px-5 pb-6 pt-6">
          <Link
            to="/"
            onClick={onClose}
            className="flex items-center gap-3 rounded-[12px]"
            aria-label="ArchitectAI home"
          >
            <img
              src="/brand/architectai-mark.png"
              alt=""
              width={38}
              height={38}
              className="h-[38px] w-[38px] rounded-[11px] border border-line bg-white object-cover"
            />
            <span className="min-w-0">
              <span className="block font-display text-[15px] font-extrabold leading-tight text-ink">
                ArchitectAI
              </span>
              <span className="block truncate text-[11px] text-muted">
                From idea to architecture
              </span>
            </span>
          </Link>
        </div>

        <nav
          aria-label="Main navigation"
          className="flex-1 space-y-6 overflow-y-auto px-3 pb-6"
        >
          {navGroups.map((group) => (
            <div key={group.label}>
              <p className="px-3 pb-2 text-[11px] font-medium text-muted">
                {group.label}
              </p>
              <div className="space-y-1">
                {group.items.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === '/'}
                    onClick={onClose}
                    className={({ isActive }) =>
                      cn(
                        'flex items-center gap-3 rounded-[10px] px-3 py-2 text-[13px] font-medium transition-colors',
                        isActive
                          ? 'bg-[#F1F1F6] text-ink'
                          : 'text-muted hover:bg-[#F5F5F9] hover:text-ink',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <item.icon
                          className={cn(
                            'h-[18px] w-[18px] shrink-0',
                            isActive ? 'text-primary' : 'text-muted',
                          )}
                          aria-hidden="true"
                        />
                        <span className="truncate">{item.label}</span>
                      </>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-line p-3">
          <div className="flex items-center gap-3 rounded-[12px] px-2 py-2">
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-primary-50 text-primary">
              <UserRound className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[13px] font-medium text-ink">
                {fullName}
              </p>
              <p className="truncate text-[11px] text-muted">
                {user?.email ?? role}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                onClose()
                void logout()
              }}
              aria-label="Sign out"
              title="Sign out"
              className="grid h-8 w-8 place-items-center rounded-full text-muted transition-colors hover:bg-white hover:text-danger"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </aside>
    </>
  )
}
