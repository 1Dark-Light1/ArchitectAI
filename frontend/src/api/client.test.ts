import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import * as authApi from './auth'
import {
  getAccessToken,
  refreshAccessToken,
  request,
  resetClientForTests,
  setAccessToken,
  setUnauthorizedHandler,
} from './client'
import { ApiError, fieldErrors } from './errors'

const fetchMock = vi.fn()

function response(status: number, body?: unknown): Response {
  const text = body === undefined ? '' : JSON.stringify(body)
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => text,
  } as unknown as Response
}

function requestHeaders(callIndex: number): Record<string, string> {
  const init = fetchMock.mock.calls[callIndex][1] as RequestInit
  return (init.headers ?? {}) as Record<string, string>
}

function clearCookies() {
  document.cookie = 'architectai_csrf=; Max-Age=0; path=/'
}

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  resetClientForTests()
  clearCookies()
})

afterEach(() => {
  vi.unstubAllGlobals()
  clearCookies()
})

describe('api client', () => {
  it('sends the bearer token and credentials', async () => {
    setAccessToken('token-1')
    fetchMock.mockResolvedValueOnce(response(200, { ok: true }))

    const data = await request<{ ok: boolean }>('/projects')

    expect(data).toEqual({ ok: true })
    expect(requestHeaders(0).Authorization).toBe('Bearer token-1')
    expect((fetchMock.mock.calls[0][1] as RequestInit).credentials).toBe(
      'include',
    )
  })

  it('refreshes once on 401 and retries the request', async () => {
    setAccessToken('old')
    fetchMock
      .mockResolvedValueOnce(
        response(401, { error: { code: 'unauthorized', message: 'expired' } }),
      )
      .mockResolvedValueOnce(
        response(200, { access_token: 'new', expires_in: 900 }),
      )
      .mockResolvedValueOnce(response(200, { ok: true }))

    const data = await request<{ ok: boolean }>('/projects')

    expect(data).toEqual({ ok: true })
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(String(fetchMock.mock.calls[1][0])).toContain('/auth/refresh')
    expect(requestHeaders(2).Authorization).toBe('Bearer new')
  })

  it('coalesces concurrent 401 responses into one refresh', async () => {
    setAccessToken('old')
    let refreshCalls = 0
    let resolveRefresh: ((value: Response) => void) | undefined

    fetchMock.mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/auth/refresh')) {
        refreshCalls += 1
        return new Promise<Response>((resolve) => {
          resolveRefresh = resolve
        })
      }
      const headers = (init?.headers ?? {}) as Record<string, string>
      if (headers.Authorization === 'Bearer old') {
        return Promise.resolve(
          response(401, { error: { code: 'unauthorized', message: 'expired' } }),
        )
      }
      return Promise.resolve(response(200, { ok: true }))
    })

    const first = request<{ ok: boolean }>('/one')
    const second = request<{ ok: boolean }>('/two')

    await vi.waitFor(() => {
      if (refreshCalls !== 1) throw new Error('refresh not started yet')
    })
    resolveRefresh?.(response(200, { access_token: 'new', expires_in: 900 }))

    const [one, two] = await Promise.all([first, second])
    expect(one).toEqual({ ok: true })
    expect(two).toEqual({ ok: true })
    expect(refreshCalls).toBe(1)
  })

  it('clears the session when refresh fails', async () => {
    setAccessToken('old')
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)
    fetchMock
      .mockResolvedValueOnce(
        response(401, { error: { code: 'unauthorized', message: 'expired' } }),
      )
      .mockResolvedValueOnce(
        response(401, {
          error: { code: 'invalid_refresh_token', message: 'expired' },
        }),
      )

    await expect(request('/projects')).rejects.toBeInstanceOf(ApiError)
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    expect(getAccessToken()).toBeNull()
  })

  it('normalizes 422 errors and extracts field errors', async () => {
    fetchMock.mockResolvedValueOnce(
      response(422, {
        error: {
          code: 'validation_error',
          message: 'Request validation failed.',
          details: [{ loc: ['body', 'email'], msg: 'Invalid email.' }],
        },
      }),
    )

    const error = await request('/projects').catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    const apiError = error as ApiError
    expect(apiError.status).toBe(422)
    expect(apiError.code).toBe('validation_error')
    expect(fieldErrors(apiError)).toEqual({ email: 'Invalid email.' })
  })

  it('stores the access token after login', async () => {
    fetchMock.mockResolvedValueOnce(
      response(200, {
        access_token: 'login-token',
        refresh_token: null,
        token_type: 'bearer',
        expires_in: 900,
      }),
    )

    await authApi.login({ email: 'user@example.com', password: 'password123' })

    expect(getAccessToken()).toBe('login-token')
  })

  it('sends the CSRF header on logout', async () => {
    document.cookie = 'architectai_csrf=csrf-token; path=/'
    fetchMock.mockResolvedValueOnce(response(204))

    await authApi.logout()

    expect(String(fetchMock.mock.calls[0][0])).toContain('/auth/logout')
    expect(requestHeaders(0)['X-CSRF-Token']).toBe('csrf-token')
  })

  it('returns null when refresh has no valid cookie', async () => {
    fetchMock.mockResolvedValueOnce(
      response(401, {
        error: { code: 'invalid_refresh_token', message: 'missing' },
      }),
    )

    const token = await refreshAccessToken()

    expect(token).toBeNull()
  })
})
