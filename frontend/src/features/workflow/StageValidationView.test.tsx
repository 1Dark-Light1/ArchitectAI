import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { ValidationPayload } from '@/api/types'
import { StageValidationView } from './StageValidationView'

const validation: ValidationPayload = {
  summary: 'Review completed.',
  checks: [
    { area: 'completeness', status: 'clear', details: null },
    { area: 'requirements', status: 'issue_found', details: 'Check this.' },
  ],
  findings: [
    {
      category: 'requirement_mismatch',
      severity: 'blocking',
      description: 'A blocking requirement issue.',
      related_requirement_ids: ['REQ-1'],
    },
  ],
  warnings: ['A warning.'],
  unresolved_assumptions: ['An unresolved assumption.'],
}

describe('StageValidationView', () => {
  it('renders summary, checks, findings, warnings and assumptions', () => {
    render(<StageValidationView validation={validation} />)

    expect(screen.getByText('Review completed.')).toBeInTheDocument()
    expect(screen.getByText('Check this.')).toBeInTheDocument()
    expect(screen.getByText('A blocking requirement issue.')).toBeInTheDocument()
    expect(screen.getByText('A warning.')).toBeInTheDocument()
    expect(screen.getByText('An unresolved assumption.')).toBeInTheDocument()
    expect(screen.getByText(/Related requirements: REQ-1/)).toBeInTheDocument()
  })

  it('renders an empty state when validation is not available', () => {
    render(<StageValidationView validation={null} />)

    expect(screen.getByText('No validation report yet.')).toBeInTheDocument()
  })
})
