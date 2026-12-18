import type { Project } from '@/api/types'

export function makeProject(overrides: Partial<Project> = {}): Project {
  return {
    id: 'project-1',
    name: 'Alpha platform',
    status: 'ACTIVE',
    settings: {},
    created_at: '2026-01-01T10:00:00Z',
    updated_at: '2026-01-02T10:00:00Z',
    deleted_at: null,
    description_version: 1,
    description: 'A platform for student events.',
    runs_count: 1,
    latest_run: {
      run_id: 'run-1',
      status: 'COMPLETED',
      approval_mode: 'AUTOMATIC',
      pause_reason: null,
      created_at: '2026-01-02T09:00:00Z',
      completed_at: '2026-01-02T09:10:00Z',
      completed_stages: 7,
      total_stages: 7,
      current_stage: null,
      progress_percent: 100,
    },
    ...overrides,
  }
}
