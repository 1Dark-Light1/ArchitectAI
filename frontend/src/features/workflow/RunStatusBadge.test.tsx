import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { RunStatus } from '@/api/types'
import { StatusBadge } from '@/components/ui/Badge'

const runStatusLabels: Record<RunStatus, string> = {
  PENDING: 'Pending',
  RUNNING: 'Running',
  PAUSED: 'Paused',
  NEEDS_REVIEW: 'Needs review',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
}

describe('run status display', () => {
  it.each(Object.entries(runStatusLabels))(
    'renders the backend RunStatus %s as %s',
    (status, label) => {
      render(<StatusBadge status={status} />)

      expect(screen.getByText(label)).toBeInTheDocument()
    },
  )

  it.each([
    ['PENDING', 'Pending'],
    ['RUNNING', 'Running'],
    ['COMPLETED', 'Completed'],
    ['FAILED', 'Failed'],
    ['INVALIDATED', 'Invalidated'],
    ['SKIPPED', 'Skipped'],
  ])('renders the stage/substage status %s', (status, label) => {
    render(<StatusBadge status={status} />)

    expect(screen.getByText(label)).toBeInTheDocument()
  })

  it.each([
    ['PENDING', 'Pending'],
    ['APPROVED', 'Approved'],
    ['REJECTED', 'Rejected'],
    ['NOT_REQUIRED', 'No approval'],
  ])('renders the approval status %s', (status, label) => {
    render(<StatusBadge status={status} />)

    expect(screen.getByText(label)).toBeInTheDocument()
  })
})
