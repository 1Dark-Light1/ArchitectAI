import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { RetrievalSnapshotItem, RunKnowledge } from '@/api/types'
import { KnowledgeSnapshotCard } from './KnowledgeSnapshotCard'

const SHA = 'a'.repeat(64)

function snapshot(overrides: Partial<RetrievalSnapshotItem> = {}): RetrievalSnapshotItem {
  return {
    id: 's1',
    stage_key: 'TECHNOLOGY_SELECTION',
    mode: 'retrieval',
    algorithm_version: 'kb-retrieval-1',
    catalog_fingerprint: 'b'.repeat(64),
    content_sha256: SHA,
    token_estimate: 1200,
    created_at: '2026-01-02T10:00:00Z',
    superseded_at: null,
    snapshot: {
      mode: 'retrieval',
      entries: [
        { slug: 'react', name: 'React', category: 'Frontend', technology_type: 'Library', description: 'UI', info_status: 'DRAFT' },
        { slug: 'postgresql', name: 'PostgreSQL', category: 'Databases', technology_type: 'Database', description: 'DB', info_status: 'VERIFIED' },
      ],
      relations: [{ source: 'react', target: 'vue', relation_type: 'ALTERNATIVE_TO' }],
      coverage_gaps: [{ category: 'Mobile', reason: 'no_active_entries' }],
    },
    ...overrides,
  }
}

function knowledge(snapshots: RetrievalSnapshotItem[]): RunKnowledge {
  return { run_id: 'r1', knowledge_mode: 'retrieval', snapshots }
}

describe('KnowledgeSnapshotCard', () => {
  it('shows the stored hash, entries with their review status and coverage gaps', () => {
    render(<KnowledgeSnapshotCard knowledge={knowledge([snapshot()])} />)

    expect(screen.getByText(SHA)).toBeInTheDocument()
    expect(screen.getByText('React (draft)')).toBeInTheDocument()
    expect(screen.getByText('PostgreSQL')).toBeInTheDocument()
    expect(screen.getByText(/Mobile: No active entries/)).toBeInTheDocument()
    expect(screen.getByText(/2 entries, 1 relations, 1 coverage gaps/)).toBeInTheDocument()
  })

  it('says so when no snapshot exists yet and counts kept history', () => {
    const { rerender } = render(<KnowledgeSnapshotCard knowledge={knowledge([])} />)
    expect(screen.getByText(/No snapshot is active yet/)).toBeInTheDocument()

    rerender(
      <KnowledgeSnapshotCard
        knowledge={knowledge([
          snapshot({ id: 'old', superseded_at: '2026-01-02T11:00:00Z' }),
          snapshot({ id: 'new', content_sha256: 'c'.repeat(64) }),
        ])}
      />,
    )
    expect(screen.getByText('c'.repeat(64))).toBeInTheDocument()
    expect(screen.getByText(/1 earlier snapshot\(s\) kept/)).toBeInTheDocument()
  })
})
