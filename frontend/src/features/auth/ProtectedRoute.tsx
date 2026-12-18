import { Navigate, Outlet, useLocation } from 'react-router-dom'

import { AuthLoading } from './AuthLayout'
import { useAuth } from './authContext'

type LocationState = { from?: string } | null

function safeTarget(state: unknown): string {
  const from = (state as LocationState)?.from
  return typeof from === 'string' && from.startsWith('/') ? from : '/'
}

export function ProtectedRoute() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <AuthLoading />
  if (status === 'unauthenticated') {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    )
  }
  return <Outlet />
}

export function GuestRoute() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <AuthLoading />
  if (status === 'authenticated') {
    return <Navigate to={safeTarget(location.state)} replace />
  }
  return <Outlet />
}
