const STAGE_LABELS: Record<string, string> = {
  PROJECT_ANALYSIS: 'Project analysis',
  TECHNOLOGY_SELECTION: 'Technology selection',
  ARCHITECTURE_DESIGN: 'Architecture design',
  DATABASE_DESIGN: 'Database design',
  API_DESIGN: 'API design',
  SECURITY_ANALYSIS: 'Security analysis',
  DEVELOPMENT_PLAN: 'Development plan',
}

export const TOTAL_STAGES = Object.keys(STAGE_LABELS).length

export function stageLabel(stageKey: string | null | undefined): string {
  if (!stageKey) return '—'
  return STAGE_LABELS[stageKey] ?? stageKey.replaceAll('_', ' ').toLowerCase()
}
