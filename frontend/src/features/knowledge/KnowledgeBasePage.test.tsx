import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import * as knowledgeApi from '@/api/knowledge'
import type { TechnologyDetail, TechnologySummary } from '@/api/types'
import { renderWithProviders } from '@/test/render'
import { KnowledgeBasePage } from './KnowledgeBasePage'

vi.mock('@/api/knowledge', () => ({
  listCategories: vi.fn(),
  listTechnologyTypes: vi.fn(),
  listTechnologies: vi.fn(),
  getTechnology: vi.fn(),
}))

const api = vi.mocked(knowledgeApi)

const postgres: TechnologySummary = {
  id: 't1',
  slug: 'postgresql',
  name: 'PostgreSQL',
  category_id: 'c1',
  category_name: 'Databases',
  technology_type: 'Database',
  description: 'Relational database.',
  license_type: null,
  development_complexity: 'MEDIUM',
  info_status: 'DRAFT',
  last_verified_at: null,
  source_url: 'https://www.postgresql.org/docs/',
  aliases: ['postgres'],
}

beforeEach(() => {
  api.listCategories.mockResolvedValue([
    { id: 'c1', name: 'Databases', description: null, parent_category_id: null, technology_count: 1 },
  ])
  api.listTechnologyTypes.mockResolvedValue(['Database'])
  api.listTechnologies.mockResolvedValue({ total: 1, items: [postgres] })
})

describe('KnowledgeBasePage', () => {
  it('lists catalog technologies and passes filters to the API', async () => {
    renderWithProviders(<KnowledgeBasePage />)

    expect(await screen.findByText('PostgreSQL')).toBeInTheDocument()
    expect(screen.getByText(/1 technologies in 1 categories/)).toBeInTheDocument()

    await userEvent.selectOptions(screen.getByLabelText('Category'), 'c1')
    await userEvent.type(screen.getByLabelText('Search technologies'), 'pg')

    await waitFor(() =>
      expect(api.listTechnologies).toHaveBeenLastCalledWith({
        q: 'pg',
        categoryId: 'c1',
        technologyType: undefined,
        complexity: undefined,
        limit: 18,
        offset: 0,
      }),
    )
  })

  it('opens the technology detail with relations', async () => {
    api.getTechnology.mockResolvedValue({
      ...postgres,
      use_cases: ['OLTP'],
      features: [],
      advantages: [],
      disadvantages: [],
      limitations: [],
      performance_info: {},
      scalability_info: {},
      hardware_requirements: {},
      versions: [],
      documentation: [],
      relations: [
        {
          direction: 'incoming',
          relation_type: 'INTEGRATES_WITH',
          compatibility_level: null,
          description: null,
          source_url: null,
          constraints: {},
          technology: { slug: 'django', name: 'Django' },
        },
      ],
      created_at: '2026-12-18T00:00:00Z',
      updated_at: '2026-12-18T00:00:00Z',
    } satisfies TechnologyDetail)
    renderWithProviders(<KnowledgeBasePage />)

    await userEvent.click(await screen.findByRole('button', { name: /PostgreSQL/ }))

    const dialog = await screen.findByRole('dialog')
    expect(api.getTechnology).toHaveBeenCalledWith('postgresql')
    expect(await within(dialog).findByText('Django')).toBeInTheDocument()
    expect(within(dialog).getByText('OLTP')).toBeInTheDocument()
    expect(within(dialog).getByText('Source')).toHaveAttribute(
      'href',
      'https://www.postgresql.org/docs/',
    )
  })

  it('shows an error state with retry when the catalog fails', async () => {
    api.listTechnologies.mockRejectedValue(new Error('Catalog unavailable'))
    renderWithProviders(<KnowledgeBasePage />)

    expect(await screen.findByText('Catalog unavailable')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })
})
