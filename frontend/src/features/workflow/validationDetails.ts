export function formatValidationDetails(details: unknown): string[] {
  if (!details) return []
  if (typeof details === 'string') return [details]
  if (typeof details !== 'object') return [String(details)]
  if (!Array.isArray(details)) {
    try {
      return [JSON.stringify(details, null, 2)]
    } catch {
      return [String(details)]
    }
  }
  return details.map((entry, index) => {
    if (typeof entry !== 'object' || entry === null) {
      return String(entry)
    }
    const item = entry as Record<string, unknown>
    const loc = Array.isArray(item.loc)
      ? item.loc.map((part) => String(part)).join('.')
      : typeof item.loc === 'string'
        ? item.loc
        : ''
    const message = typeof item.msg === 'string' ? item.msg : ''
    const type = typeof item.type === 'string' ? item.type : ''
    if (message) {
      return `${loc ? `${loc}: ` : ''}${message}${type ? ` (${type})` : ''}`
    }
    try {
      return `Validation error ${index + 1}: ${JSON.stringify(entry)}`
    } catch {
      return `Validation error ${index + 1}`
    }
  })
}
