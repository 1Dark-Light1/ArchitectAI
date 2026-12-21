import { useDeferredValue, useState } from 'react'
import type { ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { AlertTriangle, LibraryBig, Search, SearchX } from 'lucide-react'

import * as knowledgeApi from '@/api/knowledge'
import { queryKeys } from '@/api/queryKeys'
import type { TechnologyQuery, TechnologySummary } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Input, Select } from '@/components/ui/Field'
import { Skeleton } from '@/components/ui/Skeleton'
import { humanizeEnum } from '@/lib/format'
import { TechnologyDetailModal } from './TechnologyDetailModal'

const PAGE_SIZE = 18
const COMPLEXITIES = ['LOW', 'MEDIUM', 'HIGH', 'VERY_HIGH']

export function KnowledgeBasePage() {
  const [search, setSearch] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [technologyType, setTechnologyType] = useState('')
  const [complexity, setComplexity] = useState('')
  const [page, setPage] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const deferredSearch = useDeferredValue(search.trim())

  const categories = useQuery({
    queryKey: queryKeys.knowledgeCategories,
    queryFn: knowledgeApi.listCategories,
    staleTime: 5 * 60_000,
  })
  const types = useQuery({
    queryKey: queryKeys.knowledgeTypes,
    queryFn: knowledgeApi.listTechnologyTypes,
    staleTime: 5 * 60_000,
  })
  const params: TechnologyQuery = {
    q: deferredSearch || undefined,
    categoryId: categoryId || undefined,
    technologyType: technologyType || undefined,
    complexity: complexity || undefined,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  }
  const technologies = useQuery({
    queryKey: queryKeys.knowledgeTechnologies(params),
    queryFn: () => knowledgeApi.listTechnologies(params),
    placeholderData: keepPreviousData,
  })

  // Any filter change starts again from the first page.
  const withReset =
    <T,>(setter: (value: T) => void) =>
    (value: T) => {
      setter(value)
      setPage(0)
    }
  const hasFilters = Boolean(search || categoryId || technologyType || complexity)
  const clearFilters = () => {
    setSearch('')
    setCategoryId('')
    setTechnologyType('')
    setComplexity('')
    setPage(0)
  }

  const total = technologies.data?.total ?? 0
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const catalogSize = categories.data?.reduce((sum, c) => sum + c.technology_count, 0)

  let content: ReactNode
  if (technologies.isLoading) {
    content = (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 6 }).map((_, index) => (
          <Card key={index} className="p-5">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="mt-2 h-3 w-1/3" />
            <Skeleton className="mt-4 h-3 w-full" />
            <Skeleton className="mt-2 h-3 w-4/5" />
          </Card>
        ))}
      </div>
    )
  } else if (technologies.isError) {
    content = (
      <EmptyState
        icon={AlertTriangle}
        title="Could not load the catalog"
        description={
          technologies.error instanceof Error
            ? technologies.error.message
            : 'The Knowledge Base API did not respond.'
        }
        action={
          <Button variant="secondary" onClick={() => void technologies.refetch()}>
            Retry
          </Button>
        }
      />
    )
  } else if (total === 0 && !hasFilters) {
    content = (
      <EmptyState
        icon={LibraryBig}
        title="The catalog is empty"
        description="No technologies have been imported into the Knowledge Base yet. Run the official catalog importer for this database."
      />
    )
  } else if (total === 0) {
    content = (
      <EmptyState
        icon={SearchX}
        title="No technologies match"
        description="Try a different search term or clear the filters."
        action={
          <Button variant="secondary" onClick={clearFilters}>
            Clear filters
          </Button>
        }
      />
    )
  } else {
    content = (
      <>
        <ul
          className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
          aria-busy={technologies.isFetching}
        >
          {technologies.data?.items.map((technology) => (
            <li key={technology.id}>
              <TechnologyCard
                technology={technology}
                onOpen={() => setSelected(technology.slug)}
              />
            </li>
          ))}
        </ul>
        <nav
          className="mt-6 flex items-center justify-between gap-3 text-[12px] text-muted"
          aria-label="Catalog pages"
        >
          <span>
            {total} {total === 1 ? 'technology' : 'technologies'} · page {page + 1} of{' '}
            {pageCount}
          </span>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={page === 0}
              onClick={() => setPage((value) => value - 1)}
            >
              Previous
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={page + 1 >= pageCount}
              onClick={() => setPage((value) => value + 1)}
            >
              Next
            </Button>
          </div>
        </nav>
      </>
    )
  }

  return (
    <div>
      <PageHeader
        title="Knowledge Base"
        description={
          catalogSize === undefined
            ? 'Technology catalog used by the workflow for technology selection.'
            : `${catalogSize} technologies in ${categories.data?.length ?? 0} categories, used by the workflow for technology selection.`
        }
      />

      <Card className="mb-5 grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-[minmax(0,2fr)_repeat(3,minmax(0,1fr))]">
        <label className="relative block">
          <span className="sr-only">Search technologies</span>
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <Input
            type="search"
            value={search}
            maxLength={200}
            onChange={(event) => withReset(setSearch)(event.target.value)}
            placeholder="Search name, alias or description"
            className="pl-9"
          />
        </label>
        <label>
          <span className="sr-only">Category</span>
          <Select
            value={categoryId}
            onChange={(event) => withReset(setCategoryId)(event.target.value)}
          >
            <option value="">All categories</option>
            {categories.data?.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name} ({category.technology_count})
              </option>
            ))}
          </Select>
        </label>
        <label>
          <span className="sr-only">Technology type</span>
          <Select
            value={technologyType}
            onChange={(event) => withReset(setTechnologyType)(event.target.value)}
          >
            <option value="">All types</option>
            {types.data?.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </Select>
        </label>
        <label>
          <span className="sr-only">Development complexity</span>
          <Select
            value={complexity}
            onChange={(event) => withReset(setComplexity)(event.target.value)}
          >
            <option value="">Any complexity</option>
            {COMPLEXITIES.map((value) => (
              <option key={value} value={value}>
                {humanizeEnum(value)} complexity
              </option>
            ))}
          </Select>
        </label>
      </Card>

      {content}

      <TechnologyDetailModal slug={selected} onClose={() => setSelected(null)} />
    </div>
  )
}

function TechnologyCard({
  technology,
  onOpen,
}: {
  technology: TechnologySummary
  onOpen: () => void
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex h-full w-full flex-col rounded-card border border-line bg-surface p-5 text-left shadow-card transition hover:border-primary/40 hover:shadow-pop focus:outline-none focus-visible:ring-4 focus-visible:ring-primary/15"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate font-display text-[15px] font-bold text-ink">
            {technology.name}
          </p>
          <p className="truncate text-[11px] text-muted">{technology.category_name}</p>
        </div>
        <Badge tone="primary">{technology.technology_type}</Badge>
      </div>
      <p className="mt-3 line-clamp-3 text-[12px] leading-relaxed text-muted">
        {technology.description}
      </p>
      <div className="mt-auto flex flex-wrap gap-1.5 pt-4">
        {technology.development_complexity ? (
          <Badge tone="neutral">
            {humanizeEnum(technology.development_complexity)} complexity
          </Badge>
        ) : null}
        <Badge tone={technology.info_status === 'VERIFIED' ? 'success' : 'neutral'}>
          {humanizeEnum(technology.info_status)}
        </Badge>
      </div>
    </button>
  )
}
