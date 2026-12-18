import { csrfHeaders, request, setAccessToken } from './client'
import type {
  LoginPayload,
  RegisterPayload,
  TokenResponse,
  User,
} from './types'

export async function register(payload: RegisterPayload): Promise<User> {
  return request<User>('/auth/register', {
    method: 'POST',
    body: payload,
    auth: false,
    retryOn401: false,
  })
}

export async function login(payload: LoginPayload): Promise<TokenResponse> {
  const tokens = await request<TokenResponse>('/auth/login', {
    method: 'POST',
    body: payload,
    auth: false,
    retryOn401: false,
  })
  setAccessToken(tokens.access_token)
  return tokens
}

export async function me(): Promise<User> {
  return request<User>('/auth/me')
}

export async function logout(): Promise<void> {
  await request<void>('/auth/logout', {
    method: 'POST',
    auth: false,
    retryOn401: false,
    headers: csrfHeaders(),
  })
}

export { refreshAccessToken } from './client'
