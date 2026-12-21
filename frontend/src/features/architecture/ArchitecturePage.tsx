import { useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertTriangle, ArrowUpRight, Database, FolderKanban, Network } from 'lucide-react'

import type { RunStageResult } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { buttonClasses } from '@/components/ui/buttonStyles'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Select } from '@/components/ui/Field'
import { Skeleton } from '@/components/ui/Skeleton'
import { Tabs } from '@/components/ui/Tabs'
import { useProjectRuns, useProjects } from '@/features/projects/hooks'
import { useRunResults } from '@/features/workflow/hooks'
import { formatDateTime } from '@/lib/format'
import { ArchitectureDiagram, ErDiagram } from './Diagrams'
import {
  readArchitecture,
  readDatabase,
  type ArchitectureModel,
  type DatabaseModel,
} from './diagramModel'

type View = 'architecture' | 'database'

const VIEWS = [
  { value: 'architecture', label: 'Architecture' },
  { value: 'database', label: 'Database design' },
]

export function ArchitecturePage() {
  const [params, setParams] = useSearchParams()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const projects = useProjects()

  const withRuns = (projects.data ?? []).filter((project) => project.latest_run)
  // A run link (from the run page) names no project: don't pair it with another project's name.
  const projectId = params.get('project') ?? (params.get('run') ? undefined : withRuns[0]?.id)
  const project = withRuns.find((item) => item.id === projectId)
  const runs = useProjectRuns(project?.id)
  const runId = params.get('run') ?? project?.latest_run?.run_id
  const view: View = params.get('view') === 'database' ? 'database' : 'architecture'
  const results = useRunResults(runId, false)

  const update = (next: Record<string, string | null>) => {
    setSelectedId(null)
    setParams(
      (current) => {
        const copy = new URLSearchParams(current)
        for (const [key, value] of Object.entries(next)) {
          if (value) copy.set(key, value)
          else copy.delete(key)
        }
        return copy
      },
      { replace: true },
    )
  }

  const header = (
    <PageHeader
      title="Architecture"
      description="Interactive component and entity-relationship diagrams generated from real workflow results."
      actions={
        runId ? (
          <Link to={`/workflow/${runId}`} className={buttonClasses('secondary', 'md')}>
            Open run
            <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        ) : null
      }
    />
  )

  if (projects.isLoading) {
    return (
      <div>
        {header}
        <Skeleton className="h-[560px] rounded-card" />
      </div>
    )
  }
  if (projects.isError) {
    return (
      <div>
        {header}
        <EmptyState
          icon={AlertTriangle}
          title="Could not load projects"
          description={projects.error instanceof Error ? projects.error.message : 'The API did not respond.'}
          action={
            <Button variant="secondary" onClick={() => void projects.refetch()}>
              Retry
            </Button>
          }
        />
      </div>
    )
  }
  if (!runId) {
    return (
      <div>
        {header}
        <EmptyState
          icon={FolderKanban}
          title="No workflow runs yet"
          description="Start a workflow for a project. Diagrams appear once the Architecture design and Database design stages produce results."
          action={
            <Link to="/projects" className={buttonClasses('primary', 'md')}>
              Go to projects
            </Link>
          }
        />
      </div>
    )
  }

  const stage = (key: string): RunStageResult | undefined =>
    results.data?.stages.find((item) => item.stage_key === key)
  const architectureStage = stage('ARCHITECTURE_DESIGN')
  const databaseStage = stage('DATABASE_DESIGN')
  const architecture = readArchitecture(architectureStage?.content.generated_result)
  const database = readDatabase(databaseStage?.content.generated_result)
  const activeStage = view === 'architecture' ? architectureStage : databaseStage

  let body: ReactNode
  if (results.isLoading) {
    body = <Skeleton className="h-[560px] rounded-card" />
  } else if (results.isError) {
    body = (
      <EmptyState
        icon={AlertTriangle}
        title="Could not load run results"
        description={results.error instanceof Error ? results.error.message : 'The API did not respond.'}
        action={
          <Button variant="secondary" onClick={() => void results.refetch()}>
            Retry
          </Button>
        }
      />
    )
  } else if (view === 'architecture' && architecture) {
    body = (
      <DiagramLayout
        diagram={
          <ArchitectureDiagram
            model={architecture}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        }
        details={<ArchitectureDetails model={architecture} selectedId={selectedId} />}
      />
    )
  } else if (view === 'database' && database) {
    body = (
      <DiagramLayout
        diagram={<ErDiagram model={database} selectedId={selectedId} onSelect={setSelectedId} />}
        details={<DatabaseDetails model={database} selectedId={selectedId} />}
      />
    )
  } else {
    body = (
      <EmptyState
        icon={view === 'architecture' ? Network : Database}
        title={
          view === 'architecture'
            ? 'No architecture result in this run'
            : 'No database design result in this run'
        }
        description={
          activeStage
            ? `The stage is ${activeStage.status.toLowerCase()}; a diagram is drawn only from a stored result with components or entities.`
            : 'This stage has not run yet. Resume or start the workflow to generate it.'
        }
      />
    )
  }

  return (
    <div>
      {header}
      <Card className="mb-4 flex flex-col gap-3 p-4 lg:flex-row lg:items-center">
        <label className="min-w-0 flex-1">
          <span className="sr-only">Project</span>
          <Select
            value={project?.id ?? ''}
            onChange={(event) => update({ project: event.target.value, run: null })}
          >
            {project ? null : <option value="">Run from link</option>}
            {withRuns.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </label>
        {project && (runs.data?.length ?? 0) > 1 ? (
          <label className="min-w-0 flex-1">
            <span className="sr-only">Run</span>
            <Select value={runId} onChange={(event) => update({ run: event.target.value })}>
              {runs.data?.map((run) => (
                <option key={run.id} value={run.id}>
                  {formatDateTime(run.created_at)} · {run.status.toLowerCase()} ·{' '}
                  {run.completed_stages}/7
                </option>
              ))}
            </Select>
          </label>
        ) : null}
        <div className="flex items-center gap-3">
          {activeStage ? <StatusBadge status={activeStage.status} /> : null}
          <Tabs
            items={VIEWS}
            value={view}
            onChange={(value) => update({ view: value === 'database' ? 'database' : null })}
            ariaLabel="Diagram"
          />
        </div>
      </Card>
      {body}
    </div>
  )
}

function DiagramLayout({ diagram, details }: { diagram: ReactNode; details: ReactNode }) {
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
      {diagram}
      <Card className="xl:max-h-[560px] xl:overflow-y-auto">{details}</Card>
    </div>
  )
}

function ListSection({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null
  return (
    <div className="mt-4">
      <h3 className="mb-1.5 text-[12px] font-semibold text-ink">{title}</h3>
      <ul className="list-disc space-y-1 pl-4 text-[12px] text-muted">
        {items.map((item, index) => (
          // Generated text can repeat, so the position is the stable key.
          <li key={index}>{item}</li>
        ))}
      </ul>
    </div>
  )
}

function ArchitectureDetails({
  model,
  selectedId,
}: {
  model: ArchitectureModel
  selectedId: string | null
}) {
  const component = model.components.find((item) => item.id === selectedId)
  if (component) {
    const outgoing = model.connections.filter((c) => c.source_component_id === component.id)
    const incoming = model.connections.filter((c) => c.target_component_id === component.id)
    const name = (id: string) => model.components.find((c) => c.id === id)?.name ?? id
    return (
      <>
        <CardHeader>
          <CardTitle>{component.name}</CardTitle>
        </CardHeader>
        <CardContent className="text-[12px]">
          <p className="leading-relaxed text-ink">{component.responsibility}</p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {component.technologies.map((technology) => (
              <Badge key={technology} tone="primary">
                {technology}
              </Badge>
            ))}
          </div>
          <ListSection
            title="Calls"
            items={outgoing.map(
              (c) => `${name(c.target_component_id)}: ${c.communication}${c.data_flow ? ` (${c.data_flow})` : ''}`,
            )}
          />
          <ListSection
            title="Called by"
            items={incoming.map(
              (c) => `${name(c.source_component_id)}: ${c.communication}${c.data_flow ? ` (${c.data_flow})` : ''}`,
            )}
          />
        </CardContent>
      </>
    )
  }
  return (
    <>
      <CardHeader>
        <CardTitle>{model.style ?? 'Architecture'}</CardTitle>
      </CardHeader>
      <CardContent className="text-[12px] text-muted">
        <p>
          {model.components.length} components, {model.connections.length} connections. Select a
          component to see its responsibility and connections.
        </p>
        <ListSection title="External integrations" items={model.integrations} />
      </CardContent>
    </>
  )
}

function DatabaseDetails({
  model,
  selectedId,
}: {
  model: DatabaseModel
  selectedId: string | null
}) {
  const entity = model.entities.find((item) => item.name === selectedId)
  if (entity) {
    return (
      <>
        <CardHeader>
          <CardTitle>{entity.name}</CardTitle>
        </CardHeader>
        <CardContent className="text-[12px]">
          <p className="leading-relaxed text-ink">{entity.purpose}</p>
          <ListSection
            title="Constraints"
            items={entity.fields.flatMap((field) =>
              [
                field.foreign_key ? `${field.name} → ${field.foreign_key}` : null,
                ...field.constraints.map((constraint) => `${field.name}: ${constraint}`),
              ].filter((item): item is string => Boolean(item)),
            )}
          />
        </CardContent>
      </>
    )
  }
  return (
    <>
      <CardHeader>
        <CardTitle>{model.technology ?? 'Database design'}</CardTitle>
      </CardHeader>
      <CardContent className="text-[12px] text-muted">
        <p>
          {model.entities.length} entities, {model.relationships.length} relationships. Select an
          entity to see its purpose and constraints.
        </p>
        <ListSection title="Indexes" items={model.indexes} />
        <ListSection title="Integrity rules" items={model.integrityRules} />
      </CardContent>
    </>
  )
}
