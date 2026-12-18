import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from 'react'
import type { ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'

import * as authApi from '@/api/auth'
import {
  refreshAccessToken,
  setAccessToken,
  setUnauthorizedHandler,
} from '@/api/client'
import type { RegisterPayload, User } from '@/api/types'
import { AuthContext, type AuthStatus } from './authContext'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<User | null>(null)
  const queryClient = useQueryClient()

  const clearSession = useCallback(() => {
    setAccessToken(null)
    setUser(null)
    setStatus('unauthenticated')
    queryClient.clear()
  }, [queryClient])

  useEffect(() => {
    setUnauthorizedHandler(clearSession)
    return () => setUnauthorizedHandler(null)
  }, [clearSession])

  useEffect(() => {
    let cancelled = false
    const bootstrap = async () => {
      try {
        const token = await refreshAccessToken()
        if (cancelled) return
        if (!token) {
          clearSession()
          return
        }
        const profile = await authApi.me()
        if (cancelled) return
        setUser(profile)
        setStatus('authenticated')
      } catch {
        if (!cancelled) clearSession()
      }
    }
    void bootstrap()
    return () => {
      cancelled = true
    }
  }, [clearSession])

  const login = useCallback(
    async (email: string, password: string) => {
      await authApi.login({ email, password })
      const profile = await authApi.me()
      queryClient.clear()
      setUser(profile)
      setStatus('authenticated')
      return profile
    },
    [queryClient],
  )

  const register = useCallback(
    async (payload: RegisterPayload) => {
      await authApi.register(payload)
      return login(payload.email, payload.password)
    },
    [login],
  )

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } finally {
      clearSession()
    }
  }, [clearSession])

  const value = useMemo(
    () => ({ status, user, login, register, logout }),
    [status, user, login, register, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
