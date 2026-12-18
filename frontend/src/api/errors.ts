export type ApiErrorBody = {
  error?: {
    code?: string
    message?: string
    details?: unknown
  }
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

export function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || error.status !== 422) return {}
  if (!Array.isArray(error.details)) return {}
  const result: Record<string, string> = {}
  for (const item of error.details) {
    if (typeof item !== 'object' || item === null) continue
    const entry = item as { loc?: unknown[]; msg?: string }
    const field = entry.loc?.[entry.loc.length - 1]
    if (typeof field === 'string' && entry.msg) {
      result[field] = entry.msg
    }
  }
  return result
}
