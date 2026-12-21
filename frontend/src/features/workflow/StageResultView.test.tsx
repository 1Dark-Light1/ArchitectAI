import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { StageResultContent } from '@/api/types'
import { StageResultView } from './StageResultView'
import { stageContent } from '@/test/workflowFixtures'

const cases: Array<{
  stageKey: string
  heading: string
  value: string
}> = [
  {
    stageKey: 'PROJECT_ANALYSIS',
    heading: 'Project overview',
    value: 'A student event platform.',
  },
  {
    stageKey: 'TECHNOLOGY_SELECTION',
    heading: 'Overall justification',
    value: 'The selected stack is cohesive.',
  },
  {
    stageKey: 'ARCHITECTURE_DESIGN',
    heading: 'Architectural style',
    value: 'Layered monolith.',
  },
  {
    stageKey: 'DATABASE_DESIGN',
    heading: 'Database technology',
    value: 'PostgreSQL',
  },
  {
    stageKey: 'API_DESIGN',
    heading: 'Endpoints',
    value: 'List events.',
  },
  {
    stageKey: 'SECURITY_ANALYSIS',
    heading: 'Assessment summary',
    value: 'No critical risks were confirmed.',
  },
  {
    stageKey: 'DEVELOPMENT_PLAN',
    heading: 'Implementation phases',
    value: 'Project skeleton',
  },
]

describe('StageResultView', () => {
  it.each(cases)(
    'renders the $stageKey renderer using the exact generated_result fields',
    ({ stageKey, heading, value }) => {
      render(
        <StageResultView stageKey={stageKey} content={stageContent(stageKey)} />,
      )

      expect(screen.getByText(heading)).toBeInTheDocument()
      expect(screen.getByText(value)).toBeInTheDocument()
      expect(screen.getByText('Raw generated result')).toBeInTheDocument()
    },
  )

  it('shows where each technology came from only in Knowledge Base runs', () => {
    const base = stageContent('TECHNOLOGY_SELECTION')
    const generated = base.generated_result as {
      technologies: Array<Record<string, unknown>>
    }
    const content = {
      ...base,
      generated_result: {
        ...generated,
        technologies: [
          { ...generated.technologies[0], source: 'knowledge_base', kb_slug: 'react' },
          { ...generated.technologies[0], recommended: 'Vite', source: 'general_knowledge' },
        ],
      },
    } as StageResultContent
    render(<StageResultView stageKey="TECHNOLOGY_SELECTION" content={content} />)

    expect(screen.getByText('Knowledge Base: react')).toBeInTheDocument()
    expect(screen.getByText('General knowledge')).toBeInTheDocument()
  })

  it('shows no source badge for baseline results', () => {
    render(
      <StageResultView
        stageKey="TECHNOLOGY_SELECTION"
        content={stageContent('TECHNOLOGY_SELECTION')}
      />,
    )
    expect(screen.queryByText(/Knowledge Base:/)).not.toBeInTheDocument()
    expect(screen.queryByText('General knowledge')).not.toBeInTheDocument()
  })

  it('renders an explicit empty state when a stage has no result', () => {
    render(<StageResultView stageKey="PROJECT_ANALYSIS" content={{}} />)

    expect(screen.getByText('No generated result yet.')).toBeInTheDocument()
  })

  it('falls back to raw JSON for an unknown stage type', () => {
    const content: StageResultContent = {
      generated_result: { future_field: 'future value' },
    }
    render(<StageResultView stageKey="FUTURE_STAGE" content={content} />)

    expect(
      screen.getByText(/no specialised renderer/i),
    ).toBeInTheDocument()
    expect(screen.getByText('Raw stage result')).toBeInTheDocument()
  })
})
