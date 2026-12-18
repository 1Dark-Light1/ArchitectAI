import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import * as projectsApi from '@/api/projects'
import { makeProject } from '@/test/factories'
import { renderWithProviders } from '@/test/render'
import { ProjectsPage } from './ProjectsPage'

vi.mock('@/api/projects', () => ({
  listProjects: vi.fn(),
  getProject: vi.fn(),
  createProject: vi.fn(),
  updateProject: vi.fn(),
  deleteProject: vi.fn(),
  listProjectRuns: vi.fn(),
}))

const mocked = vi.mocked(projectsApi)

beforeEach(() => {
  for (const fn of Object.values(mocked)) {
    fn.mockReset()
  }
})

describe('ProjectsPage', () => {
  it('renders projects and filters by search and status', async () => {
    const archived = makeProject({
      id: 'project-2',
      name: 'Beta archive',
      status: 'ARCHIVED',
      latest_run: null,
      runs_count: 0,
    })
    mocked.listProjects.mockResolvedValue([
      makeProject(),
      archived,
      makeProject({ id: 'project-3', name: 'Gamma store' }),
    ])
    renderWithProviders(<ProjectsPage />)

    expect(await screen.findByText('Alpha platform')).toBeInTheDocument()
    expect(screen.getByText('Beta archive')).toBeInTheDocument()
    expect(screen.getByText('Gamma store')).toBeInTheDocument()

    const search = screen.getByLabelText('Search projects')
    await userEvent.type(search, 'beta')
    await waitFor(() => {
      expect(screen.queryByText('Alpha platform')).not.toBeInTheDocument()
    })
    expect(screen.getByText('Beta archive')).toBeInTheDocument()

    await userEvent.clear(search)
    await userEvent.click(screen.getByRole('tab', { name: /Archived/ }))
    await waitFor(() => {
      expect(screen.queryByText('Alpha platform')).not.toBeInTheDocument()
    })
    expect(screen.getByText('Beta archive')).toBeInTheDocument()
  })

  it('shows an empty state when there are no projects', async () => {
    mocked.listProjects.mockResolvedValue([])
    renderWithProviders(<ProjectsPage />)

    expect(await screen.findByText('No projects yet')).toBeInTheDocument()
  })

  it('shows an error state and retries', async () => {
    mocked.listProjects.mockRejectedValueOnce(
      new ApiError(500, 'internal_error', 'Projects unavailable.'),
    )
    renderWithProviders(<ProjectsPage />)

    expect(await screen.findByText('Could not load projects')).toBeInTheDocument()
    mocked.listProjects.mockResolvedValueOnce([makeProject()])
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Alpha platform')).toBeInTheDocument()
  })

  it('creates a project from the modal', async () => {
    mocked.listProjects.mockResolvedValue([])
    mocked.createProject.mockResolvedValue(
      makeProject({ id: 'new-project', name: 'New project' }),
    )
    renderWithProviders(<ProjectsPage />)

    const buttons = await screen.findAllByRole('button', { name: 'New project' })
    await userEvent.click(buttons[0])
    await userEvent.type(screen.getByLabelText('Project name'), 'New project')
    await userEvent.type(
      screen.getByLabelText('Description'),
      'A description of the new project.',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Create project' }))

    await waitFor(() => {
      expect(mocked.createProject).toHaveBeenCalledWith({
        name: 'New project',
        description: 'A description of the new project.',
      })
    })
  })

  it('shows backend field errors when project creation fails with 422', async () => {
    mocked.listProjects.mockResolvedValue([])
    mocked.createProject.mockRejectedValue(
      new ApiError(422, 'validation_error', 'Request validation failed.', [
        { loc: ['body', 'name'], msg: 'Name is not acceptable.' },
      ]),
    )
    renderWithProviders(<ProjectsPage />)

    const buttons = await screen.findAllByRole('button', { name: 'New project' })
    await userEvent.click(buttons[0])
    await userEvent.type(screen.getByLabelText('Project name'), 'Valid name')
    await userEvent.type(
      screen.getByLabelText('Description'),
      'A valid description.',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Create project' }))

    expect(await screen.findByText('Name is not acceptable.')).toBeInTheDocument()
    expect(screen.getByText('Could not create project')).toBeInTheDocument()
    expect(screen.getByLabelText('Project name')).toBeInTheDocument()
  })

  it('edits a project and only sends changed fields', async () => {
    const project = makeProject()
    mocked.listProjects.mockResolvedValue([project])
    mocked.updateProject.mockResolvedValue(
      makeProject({ name: 'Alpha renamed' }),
    )
    renderWithProviders(<ProjectsPage />)

    await screen.findByText('Alpha platform')
    await userEvent.click(
      screen.getByRole('button', { name: 'Edit Alpha platform' }),
    )
    const nameInput = screen.getByLabelText('Project name')
    await userEvent.clear(nameInput)
    await userEvent.type(nameInput, 'Alpha renamed')
    await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(mocked.updateProject).toHaveBeenCalledWith('project-1', {
        name: 'Alpha renamed',
      })
    })
  })

  it('shows backend field errors when project update fails with 422', async () => {
    mocked.listProjects.mockResolvedValue([makeProject()])
    mocked.updateProject.mockRejectedValue(
      new ApiError(422, 'validation_error', 'Request validation failed.', [
        { loc: ['body', 'name'], msg: 'Name is not acceptable.' },
      ]),
    )
    renderWithProviders(<ProjectsPage />)

    await screen.findByText('Alpha platform')
    await userEvent.click(
      screen.getByRole('button', { name: 'Edit Alpha platform' }),
    )
    const nameInput = screen.getByLabelText('Project name')
    await userEvent.clear(nameInput)
    await userEvent.type(nameInput, 'Invalid name')
    await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(await screen.findByText('Name is not acceptable.')).toBeInTheDocument()
    expect(screen.getByText('Could not update project')).toBeInTheDocument()
    expect(screen.getByLabelText('Project name')).toBeInTheDocument()
  })

  it('deletes a project after confirmation', async () => {
    mocked.listProjects.mockResolvedValue([makeProject()])
    mocked.deleteProject.mockResolvedValue(undefined)
    renderWithProviders(<ProjectsPage />)

    await screen.findByText('Alpha platform')
    await userEvent.click(
      screen.getByRole('button', { name: 'Delete Alpha platform' }),
    )
    await userEvent.click(
      screen.getByRole('button', { name: 'Delete project' }),
    )

    await waitFor(() => {
      expect(mocked.deleteProject).toHaveBeenCalledWith('project-1')
    })
  })

  it('keeps the dialog open and explains an active-run conflict', async () => {
    mocked.listProjects.mockResolvedValue([makeProject()])
    mocked.deleteProject.mockRejectedValue(
      new ApiError(
        409,
        'active_run_exists',
        'A project with an active workflow run cannot be deleted.',
      ),
    )
    renderWithProviders(<ProjectsPage />)

    await screen.findByText('Alpha platform')
    await userEvent.click(
      screen.getByRole('button', { name: 'Delete Alpha platform' }),
    )
    await userEvent.click(
      screen.getByRole('button', { name: 'Delete project' }),
    )

    expect(
      (
        await screen.findAllByText(
          'A project with an active workflow run cannot be deleted.',
        )
      ).length,
    ).toBeGreaterThan(0)
    expect(screen.getByText('Could not delete project')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Delete project' }),
    ).toBeInTheDocument()
  })
})
