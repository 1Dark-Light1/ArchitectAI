import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const authState = vi.hoisted(() => ({
  status: 'unauthenticated' as 'loading' | 'authenticated' | 'unauthenticated',
  user: null,
  login: async () => {
    throw new Error('not used')
  },
  register: async () => {
    throw new Error('not used')
  },
  logout: async () => undefined,
}))

vi.mock('./authContext', () => ({
  useAuth: () => authState,
}))

import { GuestRoute, ProtectedRoute } from './ProtectedRoute'

function renderProtected() {
  return render(
    <MemoryRouter initialEntries={['/private']}>
      <Routes>
        <Route element={<ProtectedRoute />}>
          <Route path="/private" element={<div>Private area</div>} />
        </Route>
        <Route path="/login" element={<div>Login screen</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

function renderGuest() {
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <Routes>
        <Route element={<GuestRoute />}>
          <Route path="/login" element={<div>Login form</div>} />
        </Route>
        <Route path="/" element={<div>Home area</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  authState.status = 'unauthenticated'
})

describe('route guards', () => {
  it('redirects unauthenticated users to login', () => {
    renderProtected()
    expect(screen.getByText('Login screen')).toBeInTheDocument()
  })

  it('renders protected content for authenticated users', () => {
    authState.status = 'authenticated'
    renderProtected()
    expect(screen.getByText('Private area')).toBeInTheDocument()
  })

  it('shows the loading state while the session is restored', () => {
    authState.status = 'loading'
    renderProtected()
    expect(screen.getByText(/Preparing workspace/)).toBeInTheDocument()
  })

  it('redirects authenticated users away from login', () => {
    authState.status = 'authenticated'
    renderGuest()
    expect(screen.getByText('Home area')).toBeInTheDocument()
  })
})
