import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi, beforeEach } from 'vitest'

import { ApiError } from '@/api/errors'
import * as runsApi from '@/api/runs'
import { makeProject } from '@/test/factories'
import { renderWithProviders } from '@/test/render'
import { StartRunModal } from './StartRunModal'

vi.mock('@/api/runs', () => ({
  startRun: vi.fn(),
}))

const mocked = vi.mocked(runsApi)

function TestModal({ project }: { project: ReturnType<typeof makeProject> }) {
  const [open, setOpen] = useState(true)
  if (!open) return <p>closed</p>
  return <StartRunModal project={project} onClose={() => setOpen(false)} />
}

beforeEach(() => {
  window.localStorage.clear()
  mocked.startRun.mockReset()
  mocked.startRun.mockResolvedValue({
    run_id: 'run-new',
    status: 'PENDING',
    message: 'accepted',
  })
})

describe('StartRunModal', () => {
  it('starts a run using the latest description and selected approval mode', async () => {
    renderWithProviders(<TestModal project={makeProject()} />)

    await userEvent.selectOptions(screen.getByLabelText('Approval mode'), 'MANUAL')
    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))

    await waitFor(() => {
      expect(mocked.startRun).toHaveBeenCalledWith(
        'project-1',
        { approval_mode: 'MANUAL' },
        expect.any(String),
      )
    })
  })

  it('blocks start when the project already has an active run', () => {
    renderWithProviders(
      <TestModal
        project={makeProject({
          latest_run: {
            ...makeProject().latest_run!,
            status: 'RUNNING',
          },
        })}
      />,
    )

    expect(screen.getByRole('button', { name: 'Start run' })).toBeDisabled()
    expect(
      screen.getByText('This project already has an active run.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open active run/ })).toHaveAttribute(
      'href',
      '/workflow/run-1',
    )
  })

  it('blocks start when the project has no description', () => {
    renderWithProviders(<TestModal project={makeProject({ description: null })} />)

    expect(screen.getByRole('button', { name: 'Start run' })).toBeDisabled()
    expect(
      screen.getByText(/no description/i),
    ).toBeInTheDocument()
  })

  it('reuses the idempotency key after an uncertain result survives a reload', async () => {
    mocked.startRun.mockRejectedValueOnce(
      new ApiError(0, 'network_error', 'The API could not be reached.'),
    )
    const project = makeProject()
    const first = renderWithProviders(<TestModal project={project} />)

    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))
    await waitFor(() => expect(mocked.startRun).toHaveBeenCalledTimes(1))
    first.unmount()

    renderWithProviders(<TestModal project={project} />)
    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))
    await waitFor(() => expect(mocked.startRun).toHaveBeenCalledTimes(2))

    const firstKey = mocked.startRun.mock.calls[0][2]
    const secondKey = mocked.startRun.mock.calls[1][2]
    expect(firstKey).toEqual(expect.any(String))
    expect(secondKey).toBe(firstKey)
  })

  it('clears the idempotency key after a definite queue failure', async () => {
    mocked.startRun.mockRejectedValueOnce(
      new ApiError(503, 'queue_unavailable', 'The background queue is unavailable.'),
    )
    const project = makeProject()
    const first = renderWithProviders(<TestModal project={project} />)

    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))
    await waitFor(() => expect(mocked.startRun).toHaveBeenCalledTimes(1))
    first.unmount()

    renderWithProviders(<TestModal project={project} />)
    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))
    await waitFor(() => expect(mocked.startRun).toHaveBeenCalledTimes(2))

    const firstKey = mocked.startRun.mock.calls[0][2]
    const secondKey = mocked.startRun.mock.calls[1][2]
    expect(secondKey).not.toBe(firstKey)
  })

  it('uses a new idempotency key after a run was started successfully', async () => {
    const project = makeProject()
    const first = renderWithProviders(<TestModal project={project} />)

    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))
    await waitFor(() => expect(mocked.startRun).toHaveBeenCalledTimes(1))
    first.unmount()

    renderWithProviders(<TestModal project={project} />)
    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))
    await waitFor(() => expect(mocked.startRun).toHaveBeenCalledTimes(2))

    const firstKey = mocked.startRun.mock.calls[0][2]
    const secondKey = mocked.startRun.mock.calls[1][2]
    expect(secondKey).not.toBe(firstKey)
  })

  it('shows active-run conflict from the API', async () => {
    mocked.startRun.mockRejectedValueOnce(
      new ApiError(409, 'active_run_exists', 'The project already has an active run.', {
        run_id: 'active-run',
      }),
    )
    renderWithProviders(<TestModal project={makeProject()} />)

    await userEvent.click(screen.getByRole('button', { name: 'Start run' }))

    expect(
      await screen.findByText('The project already has an active run.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open active run/ })).toHaveAttribute(
      'href',
      '/workflow/active-run',
    )
  })
})
