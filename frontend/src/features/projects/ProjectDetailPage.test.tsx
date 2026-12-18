import { screen } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import * as projectsApi from '@/api/projects'
import { makeProject } from '@/test/factories'
import { renderWithProviders } from '@/test/render'
import { ProjectDetailPage } from './ProjectDetailPage'

vi.mock('@/api/projects', () => ({
  listProjects: vi.fn(),
  getProject: vi.fn(),
  createProject: vi.fn(),
  updateProject: vi.fn(),
  deleteProject: vi.fn(),
  listProjectRuns: vi.fn(),
}))

const mocked = vi.mocked(projectsApi)

function renderDetail(projectId = 'project-1') {
  return renderWithProviders(
    <Routes>
      <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
    </Routes>,
    { route: `/projects/${projectId}` },
  )
}

beforeEach(() => {
  for (const fn of Object.values(mocked)) {
    fn.mockReset()
  }
})

describe('ProjectDetailPage', () => {
  it('renders project metadata and run history', async () => {
    mocked.getProject.mockResolvedValue(
      makeProject({
        latest_run: {
          run_id: 'run-1',
          status: 'NEEDS_REVIEW',
          approval_mode: 'MANUAL',
          pause_reason: 'approval_required',
          created_at: '2026-01-02T09:00:00Z',
          completed_at: null,
          completed_stages: 2,
          total_stages: 7,
          current_stage: 'ARCHITECTURE_DESIGN',
          progress_percent: 28.6,
        },
      }),
    )
    mocked.listProjectRuns.mockResolvedValue([
      {
        id: 'run-1',
        status: 'NEEDS_REVIEW',
        approval_mode: 'MANUAL',
        pause_reason: 'approval_required',
        created_at: '2026-01-02T09:00:00Z',
        started_at: '2026-01-02T09:00:00Z',
        completed_at: null,
        completed_stages: 2,
      },
    ])

    renderDetail()

    expect(await screen.findByText('Alpha platform')).toBeInTheDocument()
    expect(
      screen.getByText('A platform for student events.'),
    ).toBeInTheDocument()
    expect(screen.getByText('Latest run')).toBeInTheDocument()
    expect(screen.getByText('Architecture design')).toBeInTheDocument()
    expect(screen.getByText('2 / 7 stages')).toBeInTheDocument()
    expect(screen.getByText('Run history')).toBeInTheDocument()
  })

  it('shows an empty run history', async () => {
    mocked.getProject.mockResolvedValue(
      makeProject({ latest_run: null, runs_count: 0 }),
    )
    mocked.listProjectRuns.mockResolvedValue([])

    renderDetail()

    expect(
      await screen.findByText(/No workflow runs yet/),
    ).toBeInTheDocument()
    expect(screen.getByText(/No runs yet/)).toBeInTheDocument()
  })

  it('shows not found for a missing project', async () => {
    mocked.getProject.mockRejectedValue(
      new ApiError(404, 'not_found', 'Project not found.'),
    )
    mocked.listProjectRuns.mockResolvedValue([])

    renderDetail('missing')

    expect(await screen.findByText('Project not found')).toBeInTheDocument()
  })
})
