import { Link } from 'react-router-dom'
import { Compass } from 'lucide-react'
import { buttonClasses } from '@/components/ui/buttonStyles'

export function NotFoundPage() {
  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-md rounded-[20px] border border-line bg-surface p-8 text-center shadow-pop">
        <div className="mx-auto grid h-12 w-12 place-items-center rounded-[14px] bg-primary-50 text-primary">
          <Compass className="h-5 w-5" aria-hidden="true" />
        </div>
        <h1 className="mt-4 font-display text-[24px] font-bold text-ink">
          Page not found
        </h1>
        <p className="mt-2 text-[13px] text-muted">
          The page you requested does not exist in this build.
        </p>
        <Link to="/" className={buttonClasses('primary', 'md', 'mt-6 w-full')}>
          Back to dashboard
        </Link>
      </div>
    </div>
  )
}
