import type { ReactNode } from 'react'

import type {
  StageAnalysis,
  StageResultContent,
} from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { formatNumber } from '@/lib/format'
import { stageLabel } from '@/lib/stages'

type Data = Record<string, unknown>

function asRecord(value: unknown): Data | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return null
  }
  return value as Data
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function asBoolean(value: unknown): boolean | null {
  return typeof value === 'boolean' ? value : null
}

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function display(value: unknown): string {
  if (typeof value === 'string' && value.trim()) return value
  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value)
  }
  return 'Not provided'
}

function stringList(value: unknown): string[] {
  return asArray(value)
    .map((item) => asString(item))
    .filter((item): item is string => item !== null)
}

function recordList(value: unknown): Data[] {
  return asArray(value)
    .map((item) => asRecord(item))
    .filter((item): item is Data => item !== null)
}

function Section({
  title,
  description,
  children,
}: {
  title: string
  description?: string
  children: ReactNode
}) {
  return (
    <section>
      <h3 className="font-display text-[14px] font-bold text-ink">{title}</h3>
      {description ? (
        <p className="mt-1 text-[11px] leading-relaxed text-muted">{description}</p>
      ) : null}
      <div className="mt-3">{children}</div>
    </section>
  )
}

function Cards({ children }: { children: ReactNode }) {
  return <div className="space-y-2.5">{children}</div>
}

function DataCard({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-[12px] border border-line bg-surface-muted/40 p-3.5">
      {children}
    </div>
  )
}

function TextBlock({ value }: { value: unknown }) {
  const text = asString(value)
  return (
    <p className="whitespace-pre-wrap text-[12px] leading-relaxed text-ink">
      {text ?? 'Not provided.'}
    </p>
  )
}

function BulletList({ value, empty = 'None.' }: { value: unknown; empty?: string }) {
  const items = stringList(value)
  if (items.length === 0) {
    return <p className="text-[11px] text-muted">{empty}</p>
  }
  return (
    <ul className="space-y-1.5 text-[12px] leading-relaxed text-ink">
      {items.map((item, index) => (
        <li key={`${item}-${index}`} className="flex gap-2">
          <span aria-hidden="true" className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-primary/60" />
          <span>{item}</span>
        </li>
      ))}
    </ul>
  )
}

function RequirementList({ value }: { value: unknown }) {
  const items = recordList(value)
  if (items.length === 0) {
    return <p className="text-[11px] text-muted">None.</p>
  }
  return (
    <ul className="space-y-2 text-[12px] leading-relaxed text-ink">
      {items.map((item, index) => (
        <li key={`${display(item.description)}-${index}`} className="flex gap-2">
          <span aria-hidden="true" className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-primary/60" />
          <div>
            <span>{display(item.description)}</span>
            <span className="ml-1.5 text-[10px] text-muted">
              {display(item.priority)} · {display(item.source)}
            </span>
          </div>
        </li>
      ))}
    </ul>
  )
}

function Facts({ items }: { items: Array<{ label: string; value: unknown }> }) {
  return (
    <dl className="grid gap-3 text-[12px] sm:grid-cols-2">
      {items.map((item) => (
        <div key={item.label}>
          <dt className="text-[11px] text-muted">{item.label}</dt>
          <dd className="mt-0.5 whitespace-pre-wrap text-ink">
            {display(item.value)}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function JsonBlock({ value, label = 'Raw JSON' }: { value: unknown; label?: string }) {
  let content: string
  try {
    content = JSON.stringify(value, null, 2)
  } catch {
    content = 'Value cannot be displayed as JSON.'
  }
  return (
    <details className="rounded-[10px] border border-line bg-surface-muted/40 px-3 py-2">
      <summary className="cursor-pointer text-[11px] font-medium text-muted">
        {label}
      </summary>
      <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words text-[11px] leading-relaxed text-ink">
        {content}
      </pre>
    </details>
  )
}

function RawResult({ data }: { data: Data }) {
  return <JsonBlock value={data} label="Raw generated result" />
}

function Analysis({ analysis }: { analysis: StageAnalysis | Record<string, unknown> }) {
  const data = asRecord(analysis)
  if (!data) return null
  return (
    <div className="space-y-4">
      <Section title="Analysis summary">
        <TextBlock value={data.summary} />
      </Section>
      <Section title="Relevant requirements">
        <BulletList value={data.relevant_requirements} />
      </Section>
      <Section title="Constraints">
        <BulletList value={data.constraints} />
      </Section>
      <Section title="Missing information">
        <BulletList value={data.missing_information} />
      </Section>
      <Section title="Assumptions">
        <BulletList value={data.assumptions} />
      </Section>
      <Section title="Relevant previous stages">
        <BulletList
          value={asArray(data.relevant_previous_stage_ids).map((item) =>
            asString(item) ? stageLabel(asString(item)) : 'Not provided',
          )}
        />
      </Section>
    </div>
  )
}

function ProjectAnalysisResult({ data }: { data: Data }) {
  return (
    <div className="space-y-5">
      <Section title="Project overview">
        <TextBlock value={data.project_overview} />
      </Section>
      <Facts
        items={[
          { label: 'Project type', value: data.project_type },
          { label: 'Purpose', value: data.purpose },
          { label: 'Complexity assessment', value: data.complexity_assessment },
        ]}
      />
      <Section title="Target users">
        <BulletList value={data.target_users} />
      </Section>
      <Section title="Functional requirements">
        <RequirementList value={data.functional_requirements} />
      </Section>
      <Section title="Non-functional requirements">
        <RequirementList value={data.non_functional_requirements} />
      </Section>
      <Section title="Main features">
        <BulletList value={data.main_features} />
      </Section>
      <Section title="Technical constraints">
        <BulletList value={data.technical_constraints} />
      </Section>
      <Section title="Business constraints">
        <BulletList value={data.business_constraints} />
      </Section>
      <Section title="External integrations">
        <BulletList value={data.external_integrations} />
      </Section>
      <Section title="Missing information">
        <BulletList value={data.missing_information} />
      </Section>
      <Section title="Assumptions">
        <BulletList value={data.assumptions} />
      </Section>
      <RawResult data={data} />
    </div>
  )
}

function TechnologySelectionResult({ data }: { data: Data }) {
  const technologies = recordList(data.technologies)
  return (
    <div className="space-y-5">
      <Section title="Overall justification">
        <TextBlock value={data.overall_justification} />
      </Section>
      <Section title="Technologies">
        <Cards>
          {technologies.map((technology, index) => (
            <DataCard key={`${display(technology.category)}-${index}`}>
              <div className="flex flex-wrap items-center gap-2">
                <h4 className="text-[13px] font-semibold text-ink">
                  {display(technology.recommended)}
                </h4>
                <Badge tone="primary">{display(technology.category)}</Badge>
              </div>
              <p className="mt-2 text-[12px] leading-relaxed text-ink">
                {display(technology.description)}
              </p>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div>
                  <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
                    Rationale
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-ink">
                    {display(technology.rationale)}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
                    Compatibility notes
                  </p>
                  <BulletList value={technology.compatibility_notes} />
                </div>
              </div>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div>
                  <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
                    Advantages
                  </p>
                  <BulletList value={technology.advantages} />
                </div>
                <div>
                  <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
                    Disadvantages / limitations
                  </p>
                  <BulletList value={technology.disadvantages} />
                  <BulletList value={technology.limitations} />
                </div>
              </div>
              {recordList(technology.alternatives).length > 0 ? (
                <div className="mt-3 border-t border-line pt-3">
                  <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
                    Alternatives
                  </p>
                  <Cards>
                    {recordList(technology.alternatives).map((alternative, altIndex) => (
                      <div
                        key={`${display(alternative.name)}-${altIndex}`}
                        className="rounded-[10px] border border-line px-3 py-2"
                      >
                        <p className="text-[12px] font-medium text-ink">
                          {display(alternative.name)}
                        </p>
                        <p className="mt-1 text-[11px] text-muted">
                          {display(alternative.reason_not_selected)}
                        </p>
                        <div className="mt-2 grid gap-2 sm:grid-cols-2">
                          <BulletList value={alternative.advantages} />
                          <BulletList value={alternative.disadvantages} />
                        </div>
                      </div>
                    ))}
                  </Cards>
                </div>
              ) : null}
            </DataCard>
          ))}
        </Cards>
      </Section>
      <RawResult data={data} />
    </div>
  )
}

function ArchitectureDesignResult({ data }: { data: Data }) {
  const components = recordList(data.components)
  const connections = recordList(data.connections)
  return (
    <div className="space-y-5">
      <Section title="Architectural style">
        <TextBlock value={data.architectural_style} />
      </Section>
      <Section title="Components">
        <Cards>
          {components.map((component, index) => (
            <DataCard key={`${display(component.id)}-${index}`}>
              <div className="flex flex-wrap items-center gap-2">
                <h4 className="text-[13px] font-semibold text-ink">
                  {display(component.name)}
                </h4>
                <Badge tone="neutral">{display(component.id)}</Badge>
              </div>
              <p className="mt-2 text-[12px] leading-relaxed text-ink">
                {display(component.responsibility)}
              </p>
              <div className="mt-2">
                <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
                  Technologies
                </p>
                <BulletList value={component.technologies} />
              </div>
            </DataCard>
          ))}
        </Cards>
      </Section>
      <Section title="Connections">
        {connections.length === 0 ? (
          <p className="text-[11px] text-muted">No connections.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] border-collapse text-left text-[11px]">
              <thead>
                <tr className="border-b border-line text-muted">
                  <th className="py-2 pr-3 font-medium">Source</th>
                  <th className="py-2 pr-3 font-medium">Target</th>
                  <th className="py-2 pr-3 font-medium">Communication</th>
                  <th className="py-2 font-medium">Data flow</th>
                </tr>
              </thead>
              <tbody>
                {connections.map((connection, index) => (
                  <tr key={index} className="border-b border-line/70 last:border-0">
                    <td className="py-2 pr-3 text-ink">{display(connection.source_component_id)}</td>
                    <td className="py-2 pr-3 text-ink">{display(connection.target_component_id)}</td>
                    <td className="py-2 pr-3 text-muted">{display(connection.communication)}</td>
                    <td className="py-2 text-muted">{display(connection.data_flow)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
      <Section title="External integrations">
        <BulletList value={data.external_integrations} />
      </Section>
      <Section title="Scalability considerations">
        <BulletList value={data.scalability_considerations} />
      </Section>
      <Section title="Maintainability considerations">
        <BulletList value={data.maintainability_considerations} />
      </Section>
      <RawResult data={data} />
    </div>
  )
}

function DatabaseDesignResult({ data }: { data: Data }) {
  const entities = recordList(data.entities)
  const relationships = recordList(data.relationships)
  return (
    <div className="space-y-5">
      <Section title="Database technology">
        <TextBlock value={data.database_technology} />
      </Section>
      <Section title="Entities">
        <Cards>
          {entities.map((entity, index) => (
            <DataCard key={`${display(entity.name)}-${index}`}>
              <h4 className="text-[13px] font-semibold text-ink">
                {display(entity.name)}
              </h4>
              <p className="mt-1 text-[11px] text-muted">
                {display(entity.purpose)}
              </p>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[540px] border-collapse text-left text-[11px]">
                  <thead>
                    <tr className="border-b border-line text-muted">
                      <th className="py-1.5 pr-3 font-medium">Field</th>
                      <th className="py-1.5 pr-3 font-medium">Type</th>
                      <th className="py-1.5 pr-3 font-medium">Nullable</th>
                      <th className="py-1.5 pr-3 font-medium">Key</th>
                      <th className="py-1.5 font-medium">Constraints</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recordList(entity.fields).map((field, fieldIndex) => (
                      <tr key={fieldIndex} className="border-b border-line/70 last:border-0">
                        <td className="py-1.5 pr-3 font-medium text-ink">{display(field.name)}</td>
                        <td className="py-1.5 pr-3 text-ink">{display(field.data_type)}</td>
                        <td className="py-1.5 pr-3 text-muted">{asBoolean(field.nullable) ? 'yes' : 'no'}</td>
                        <td className="py-1.5 pr-3 text-muted">
                          {asBoolean(field.primary_key) ? 'PK' : ''}
                          {asBoolean(field.primary_key) && field.foreign_key ? ' · ' : ''}
                          {field.foreign_key ? `FK ${display(field.foreign_key)}` : ''}
                          {!asBoolean(field.primary_key) && !field.foreign_key ? '—' : ''}
                        </td>
                        <td className="py-1.5 text-muted">
                          {stringList(field.constraints).join(', ') || '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </DataCard>
          ))}
        </Cards>
      </Section>
      <Section title="Relationships">
        {relationships.length === 0 ? (
          <p className="text-[11px] text-muted">No relationships.</p>
        ) : (
          <div className="space-y-2">
            {relationships.map((relationship, index) => (
              <DataCard key={index}>
                <p className="text-[12px] text-ink">
                  {display(relationship.source_entity)} → {display(relationship.target_entity)}
                </p>
                <p className="mt-1 text-[11px] text-muted">
                  {display(relationship.relationship_type)} · {display(relationship.cardinality)}
                </p>
              </DataCard>
            ))}
          </div>
        )}
      </Section>
      <Section title="Indexes">
        <BulletList value={data.indexes} />
      </Section>
      <Section title="Data integrity rules">
        <BulletList value={data.data_integrity_rules} />
      </Section>
      <RawResult data={data} />
    </div>
  )
}

function ApiDesignResult({ data }: { data: Data }) {
  const endpoints = recordList(data.endpoints)
  return (
    <div className="space-y-5">
      <Facts
        items={[
          { label: 'Style', value: data.style },
          { label: 'Base path', value: data.base_path },
        ]}
      />
      <Section title="Endpoints">
        {endpoints.length === 0 ? (
          <p className="text-[11px] text-muted">
            No endpoints. {display(data.not_applicable_reason)}
          </p>
        ) : (
          <Cards>
            {endpoints.map((endpoint, index) => (
              <DataCard key={index}>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="info">{display(endpoint.method)}</Badge>
                  <span className="font-mono text-[12px] font-medium text-ink">
                    {display(endpoint.path)}
                  </span>
                </div>
                <p className="mt-2 text-[12px] leading-relaxed text-ink">
                  {display(endpoint.purpose)}
                </p>
                <div className="mt-2 flex flex-wrap gap-2 text-[10px] text-muted">
                  <span>Status: {asArray(endpoint.status_codes).map(display).join(', ') || '—'}</span>
                  <span>Authentication: {display(endpoint.authentication)}</span>
                  <span>Authorization: {display(endpoint.authorization)}</span>
                </div>
                <div className="mt-3 grid gap-2 sm:grid-cols-3">
                  <JsonBlock value={endpoint.parameters} label="Parameters" />
                  <JsonBlock value={endpoint.request_schema} label="Request schema" />
                  <JsonBlock value={endpoint.response_schema} label="Response schema" />
                </div>
              </DataCard>
            ))}
          </Cards>
        )}
      </Section>
      <Section title="Documentation requirements">
        <BulletList value={data.documentation_requirements} />
      </Section>
      {asString(data.not_applicable_reason) ? (
        <Section title="Not applicable reason">
          <TextBlock value={data.not_applicable_reason} />
        </Section>
      ) : null}
      <RawResult data={data} />
    </div>
  )
}

function riskTone(severity: unknown): 'neutral' | 'warning' | 'danger' {
  const value = (asString(severity) ?? '').toLowerCase()
  if (value === 'critical' || value === 'high') return 'danger'
  if (value === 'medium' || value === 'low') return 'warning'
  return 'neutral'
}

function SecurityAnalysisResult({ data }: { data: Data }) {
  const risks = recordList(data.risks)
  return (
    <div className="space-y-5">
      <Section title="Assessment summary">
        <TextBlock value={data.assessment_summary} />
      </Section>
      <Section title="Risks">
        {risks.length === 0 ? (
          <p className="text-[11px] text-muted">No risks reported.</p>
        ) : (
          <Cards>
            {risks.map((risk, index) => (
              <DataCard key={`${display(risk.title)}-${index}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <h4 className="text-[13px] font-semibold text-ink">
                    {display(risk.title)}
                  </h4>
                  <Badge tone={riskTone(risk.severity)}>
                    {display(risk.severity)}
                  </Badge>
                  <Badge tone="neutral">{display(risk.classification)}</Badge>
                </div>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  <div>
                    <p className="text-[10px] font-medium uppercase tracking-wide text-muted">Impact</p>
                    <p className="mt-1 text-[11px] leading-relaxed text-ink">{display(risk.impact)}</p>
                  </div>
                  <div>
                    <p className="text-[10px] font-medium uppercase tracking-wide text-muted">Mitigation</p>
                    <p className="mt-1 text-[11px] leading-relaxed text-ink">{display(risk.mitigation)}</p>
                  </div>
                </div>
                <p className="mt-2 text-[10px] text-muted">
                  Related components: {stringList(risk.related_components).join(', ') || '—'}
                </p>
              </DataCard>
            ))}
          </Cards>
        )}
      </Section>
      <Section title="Authentication recommendations">
        <BulletList value={data.authentication_recommendations} />
      </Section>
      <Section title="Authorization recommendations">
        <BulletList value={data.authorization_recommendations} />
      </Section>
      <Section title="Data protection recommendations">
        <BulletList value={data.data_protection_recommendations} />
      </Section>
      <Section title="Security monitoring recommendations">
        <BulletList value={data.security_monitoring_recommendations} />
      </Section>
      <RawResult data={data} />
    </div>
  )
}

function HardwareBlock({ title, value }: { title: string; value: unknown }) {
  const data = asRecord(value)
  return (
    <div>
      <p className="text-[10px] font-medium uppercase tracking-wide text-muted">
        {title}
      </p>
      {data ? (
        <>
          <Facts
            items={[
              { label: 'CPU', value: data.cpu },
              { label: 'Memory', value: data.memory },
              { label: 'Storage', value: data.storage },
            ]}
          />
          <div className="mt-2">
            <BulletList value={data.notes} />
          </div>
        </>
      ) : (
        <p className="mt-1 text-[11px] text-muted">Not provided.</p>
      )}
    </div>
  )
}

function DevelopmentPlanResult({ data }: { data: Data }) {
  const phases = recordList(data.phases)
  return (
    <div className="space-y-5">
      <Section title="Implementation phases">
        <Cards>
          {phases.map((phase, index) => (
            <DataCard key={`${display(phase.name)}-${index}`}>
              <h4 className="text-[13px] font-semibold text-ink">
                {display(phase.name)}
              </h4>
              <p className="mt-1 text-[11px] text-muted">
                {display(phase.outcome)}
              </p>
              <div className="mt-3 space-y-2">
                {recordList(phase.tasks).map((task, taskIndex) => (
                  <div key={taskIndex} className="rounded-[10px] border border-line px-3 py-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-[12px] font-medium text-ink">{display(task.title)}</p>
                      <span className="text-[10px] text-muted">
                        {asNumber(task.estimated_days) === null
                          ? 'Estimate not provided'
                          : `${formatNumber(asNumber(task.estimated_days))} days`}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] leading-relaxed text-muted">
                      {display(task.description)}
                    </p>
                    <p className="mt-1 text-[10px] text-muted">
                      Depends on: {stringList(task.depends_on).join(', ') || '—'}
                    </p>
                  </div>
                ))}
              </div>
            </DataCard>
          ))}
        </Cards>
      </Section>
      <Section title="Recommended implementation order">
        <BulletList value={data.recommended_implementation_order} />
      </Section>
      <Section title="Testing strategy">
        <BulletList value={data.testing_strategy} />
      </Section>
      <Section title="Development tools">
        <BulletList value={data.development_tools} />
      </Section>
      <Section title="Deployment requirements">
        <BulletList value={data.deployment_requirements} />
      </Section>
      <Section title="Infrastructure requirements">
        <BulletList value={data.infrastructure_requirements} />
      </Section>
      <Section title="Hardware">
        <div className="grid gap-4 sm:grid-cols-2">
          <HardwareBlock title="Minimum hardware" value={data.minimum_hardware} />
          <HardwareBlock title="Recommended hardware" value={data.recommended_hardware} />
        </div>
      </Section>
      <Section title="Estimate assumptions">
        <BulletList value={data.estimates_assumptions} />
      </Section>
      <RawResult data={data} />
    </div>
  )
}

function EmptyStageResult() {
  return (
    <div className="rounded-[12px] border border-dashed border-line bg-surface-muted/30 px-4 py-6 text-center">
      <p className="text-[12px] font-medium text-ink">No generated result yet.</p>
      <p className="mt-1 text-[11px] text-muted">
        This stage has not produced a result for the current revision.
      </p>
    </div>
  )
}

function UnknownStageResult({ data }: { data: Data }) {
  return (
    <div className="space-y-3">
      <p className="text-[12px] text-muted">
        This stage type has no specialised renderer. Raw server data is shown
        below without assumptions about its structure.
      </p>
      <JsonBlock value={data} label="Raw stage result" />
    </div>
  )
}

export function StageResultView({
  stageKey,
  content,
}: {
  stageKey: string
  content: StageResultContent
}) {
  const generated = asRecord(content.generated_result)
  const analysis = asRecord(content.analysis)

  if (!generated) {
    return <EmptyStageResult />
  }

  let body: ReactNode
  switch (stageKey) {
    case 'PROJECT_ANALYSIS':
      body = <ProjectAnalysisResult data={generated} />
      break
    case 'TECHNOLOGY_SELECTION':
      body = <TechnologySelectionResult data={generated} />
      break
    case 'ARCHITECTURE_DESIGN':
      body = <ArchitectureDesignResult data={generated} />
      break
    case 'DATABASE_DESIGN':
      body = <DatabaseDesignResult data={generated} />
      break
    case 'API_DESIGN':
      body = <ApiDesignResult data={generated} />
      break
    case 'SECURITY_ANALYSIS':
      body = <SecurityAnalysisResult data={generated} />
      break
    case 'DEVELOPMENT_PLAN':
      body = <DevelopmentPlanResult data={generated} />
      break
    default:
      body = <UnknownStageResult data={generated} />
  }

  return (
    <div className="space-y-5">
      {body}
      {analysis ? (
        <details className="rounded-[10px] border border-line bg-surface-muted/40 px-3 py-2">
          <summary className="cursor-pointer text-[11px] font-medium text-muted">
            Analysis context
          </summary>
          <div className="mt-3">
            <Analysis analysis={analysis} />
          </div>
        </details>
      ) : null}
      {asString(content.input_summary) ? (
        <details className="rounded-[10px] border border-line bg-surface-muted/40 px-3 py-2">
          <summary className="cursor-pointer text-[11px] font-medium text-muted">
            Input summary
          </summary>
          <p className="mt-2 whitespace-pre-wrap text-[11px] leading-relaxed text-ink">
            {content.input_summary}
          </p>
        </details>
      ) : null}
    </div>
  )
}
