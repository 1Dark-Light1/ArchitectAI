const EVENT_LABELS: Record<string, string> = {
  RUN_CREATED: 'Run created',
  RUN_STARTED: 'Run started',
  RUN_RESUMED: 'Run resumed',
  RUN_COMPLETED: 'Run completed',
  RUN_FAILED: 'Run failed',
  RUN_CANCELLED: 'Run cancelled',
  RUN_PAUSED: 'Run paused',
  RUN_RECOVERED: 'Run recovered',
  STAGE_STARTED: 'Stage started',
  STAGE_COMPLETED: 'Stage completed',
  STAGE_FAILED: 'Stage failed',
  STAGE_RESET: 'Stage reset',
  STAGE_INVALIDATED: 'Stage invalidated',
  STAGE_APPROVED: 'Stage approved',
  STAGE_REJECTED: 'Stage rejected',
  STAGE_REGENERATION_REQUESTED: 'Stage regeneration requested',
  RESULT_EDITED: 'Result edited',
  RESULT_REVALIDATED: 'Result revalidated',
}

function humanize(value: string): string {
  const words = value.replaceAll('_', ' ').toLowerCase()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function eventLabel(eventType: string): string {
  return EVENT_LABELS[eventType] ?? humanize(eventType)
}
