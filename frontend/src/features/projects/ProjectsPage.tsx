import { useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import {
  AlertTriangle,
  FolderKanban,
  Plus,
  Search,
  SearchX,
} from 'lucide-react'

import type { Project, ProjectStatus } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Input } from '@/components/ui/Field'
import { Skeleton } from '@/components/ui/Skeleton'
import { Tabs, type TabItem } from '@/components/ui/Tabs'
import { DeleteProjectDialog } from './DeleteProjectDialog'
import { ProjectCard } from './ProjectCard'
import { ProjectFormModal } from './ProjectFormModal'
import { useProjects } from './hooks'

type Filter = 'ALL' | ProjectStatus
type FormState = { mode: 'create' } | { mode: 'edit'; project: Project }

export function ProjectsPage() {
  const projectsQuery = useProjects()
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<Filter>('ALL')
  const [formState, setFormState] = useState<FormState | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null)

  const projects = useMemo(
    () => projectsQuery.data ?? [],
    [projectsQuery.data],
  )

  const counts = useMemo(() => {
    const result: Record<Filter, number> = {
      ALL: projects.length,
      ACTIVE: 0,
      ARCHIVED: 0,
      COMPLETED: 0,
    }
    for (const project of projects) {
      if (project.status in result) {
        result[project.status as ProjectStatus] += 1
      }
    }
    return result
  }, [projects])

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase()
    return projects.filter((project) => {
      const matchesStatus = filter === 'ALL' || project.status === filter
      const matchesSearch =
        !query || project.name.toLowerCase().includes(query)
      return matchesStatus && matchesSearch
    })
  }, [filter, projects, search])

  const tabs: TabItem[] = [
    { value: 'ALL', label: 'All', count: counts.ALL },
    { value: 'ACTIVE', label: 'Active', count: counts.ACTIVE },
    { value: 'ARCHIVED', label: 'Archived', count: counts.ARCHIVED },
    { value: 'COMPLETED', label: 'Completed', count: counts.COMPLETED },
  ]

  const openCreate = () => setFormState({ mode: 'create' })
  const clearFilters = () => {
    setSearch('')
    setFilter('ALL')
  }

  let content: ReactNode
  if (projectsQuery.isLoading) {
    content = (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 6 }).map((_, index) => (
          <Card key={index} className="p-5">
            <div className="flex items-center gap-3">
              <Skeleton className="h-10 w-10 rounded-[12px]" />
              <div className="flex-1 space-y-2">
                <Skeleton className="h-4 w-2/3" />
                <Skeleton className="h-3 w-1/3" />
              </div>
            </div>
            <Skeleton className="mt-4 h-3 w-full" />
            <Skeleton className="mt-2 h-3 w-4/5" />
            <Skeleton className="mt-5 h-1.5 w-full" />
          </Card>
        ))}
      </div>
    )
  } else if (projectsQuery.isError) {
    content = (
      <EmptyState
        icon={AlertTriangle}
        title="Could not load projects"
        description={
          projectsQuery.error instanceof Error
            ? projectsQuery.error.message
            : 'The projects API did not respond.'
        }
        action={
          <Button
            variant="secondary"
            onClick={() => void projectsQuery.refetch()}
          >
            Retry
          </Button>
        }
      />
    )
  } else if (projects.length === 0) {
    content = (
      <EmptyState
        icon={FolderKanban}
        title="No projects yet"
        description="Create your first project to start planning its technologies and architecture."
        action={
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            New project
          </Button>
        }
      />
    )
  } else if (filtered.length === 0) {
    content = (
      <EmptyState
        icon={SearchX}
        title="No matching projects"
        description="Try a different project name or status filter."
        action={
          <Button variant="secondary" onClick={clearFilters}>
            Clear filters
          </Button>
        }
      />
    )
  } else {
    content = (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {filtered.map((project) => (
          <ProjectCard
            key={project.id}
            project={project}
            onEdit={(selected) =>
              setFormState({ mode: 'edit', project: selected })
            }
            onDelete={setDeleteTarget}
          />
        ))}
      </div>
    )
  }

  return (
    <div>
      <PageHeader
        title="Projects"
        description="Create, organise and review your architecture projects."
        actions={
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            New project
          </Button>
        }
      />

      <div className="mb-5 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <Tabs
          ariaLabel="Project status"
          value={filter}
          onChange={(value) => setFilter(value as Filter)}
          items={tabs}
          className="w-full lg:w-auto"
        />
        <div className="relative w-full lg:w-72">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <Input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search projects…"
            aria-label="Search projects"
            className="pl-9"
          />
        </div>
      </div>

      {content}

      {formState ? (
        <ProjectFormModal
          key={formState.mode === 'edit' ? formState.project.id : 'new'}
          mode={formState.mode}
          project={formState.mode === 'edit' ? formState.project : undefined}
          onClose={() => setFormState(null)}
        />
      ) : null}

      {deleteTarget ? (
        <DeleteProjectDialog
          project={deleteTarget}
          onClose={() => setDeleteTarget(null)}
        />
      ) : null}
    </div>
  )
}
