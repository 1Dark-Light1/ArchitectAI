import { ApiError, type ApiErrorBody } from './errors'
import type { TokenResponse } from './types'

const BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '/api/v1'

const CSRF_COOKIE = 'architectai_csrf'
const CSRF_HEADER = 'X-CSRF-Token'

let accessToken: string | null = null
let refreshPromise: Promise<string | null> | null = null
let unauthorizedHandler: (() => void) | null = null

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function getAccessToken(): string | null {
  return accessToken
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export function resetClientForTests(): void {
  accessToken = null
  refreshPromise = null
  unauthorizedHandler = null
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined') return null
  const prefix = `${name}=`
  for (const part of document.cookie.split('; ')) {
    if (part.startsWith(prefix)) {
      return decodeURIComponent(part.slice(prefix.length))
    }
  }
  return null
}

export function csrfHeaders(): Record<string, string> {
  const token = readCookie(CSRF_COOKIE)
  return token ? { [CSRF_HEADER]: token } : {}
}

async function readBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return undefined
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

function toApiError(status: number, payload: unknown): ApiError {
  const body = (payload ?? {}) as ApiErrorBody
  const error = body.error
  return new ApiError(
    status,
    error?.code ?? 'http_error',
    error?.message ?? `Request failed with status ${status}.`,
    error?.details,
  )
}

async function performRefresh(): Promise<string | null> {
  try {
    const response = await fetch(`${BASE_URL}/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        Accept: 'application/json',
        ...csrfHeaders(),
      },
    })
    if (!response.ok) {
      accessToken = null
      return null
    }
    const data = (await readBody(response)) as TokenResponse | undefined
    if (!data?.access_token) {
      accessToken = null
      return null
    }
    accessToken = data.access_token
    return accessToken
  } catch {
    accessToken = null
    return null
  }
}

export function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = performRefresh().finally(() => {
      refreshPromise = null
    })
  }
  return refreshPromise
}

export type RequestOptions = {
  method?: string
  body?: unknown
  auth?: boolean
  retryOn401?: boolean
  headers?: Record<string, string>
  signal?: AbortSignal
}

export async function request<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const {
    method = 'GET',
    body,
    auth = true,
    retryOn401 = true,
    headers = {},
    signal,
  } = options

  const requestHeaders: Record<string, string> = {
    Accept: 'application/json',
    ...headers,
  }
  if (body !== undefined) requestHeaders['Content-Type'] = 'application/json'
  if (auth && accessToken) {
    requestHeaders.Authorization = `Bearer ${accessToken}`
  }

  let response: Response
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers: requestHeaders,
      credentials: 'include',
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (error) {
    throw new ApiError(
      0,
      'network_error',
      error instanceof Error ? error.message : 'Network request failed.',
    )
  }

  if (response.status === 401 && auth && retryOn401) {
    const refreshed = await refreshAccessToken()
    if (refreshed) {
      return request<T>(path, { ...options, retryOn401: false })
    }
    unauthorizedHandler?.()
  }

  if (!response.ok) {
    throw toApiError(response.status, await readBody(response))
  }

  return (await readBody(response)) as T
}
