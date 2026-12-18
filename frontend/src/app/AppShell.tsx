import { useState } from 'react'
import { Outlet } from 'react-router-dom'
import { Sidebar } from '@/components/layout/Sidebar'
import { Topbar } from '@/components/layout/Topbar'

export function AppShell() {
  const [navOpen, setNavOpen] = useState(false)

  return (
    <div className="min-h-screen lg:p-5">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-6 focus:top-6 focus:z-50 focus:rounded-[10px] focus:bg-surface focus:px-4 focus:py-2 focus:text-[13px] focus:font-medium focus:text-ink focus:shadow-pop"
      >
        Skip to content
      </a>
      <div className="mx-auto flex min-h-[calc(100vh-2.5rem)] w-full max-w-[1600px] overflow-hidden bg-surface lg:rounded-[22px] lg:border lg:border-line lg:shadow-pop">
        <Sidebar open={navOpen} onClose={() => setNavOpen(false)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar onOpenNav={() => setNavOpen(true)} />
          <main
            id="main-content"
            className="flex-1 px-4 pb-10 pt-6 sm:px-7 sm:pt-8 lg:px-10"
          >
            <div className="mx-auto w-full max-w-[1280px]">
              <Outlet />
            </div>
          </main>
        </div>
      </div>
    </div>
  )
}
