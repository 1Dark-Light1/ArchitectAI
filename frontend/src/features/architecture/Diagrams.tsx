import '@xyflow/react/dist/style.css'

import { useMemo } from 'react'
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react'
import { KeyRound, Link2 } from 'lucide-react'

import type { ArchitectureComponent, DatabaseEntity } from '@/api/types'
import {
  entityKeyResolver,
  layeredLayout,
  type ArchitectureModel,
  type DatabaseModel,
} from './diagramModel'

type ComponentNode = Node<{ component: ArchitectureComponent; selected: boolean }, 'component'>
type EntityNode = Node<{ entity: DatabaseEntity; selected: boolean }, 'entity'>

const COMPONENT_WIDTH = 240
const COMPONENT_HEIGHT = 110
const ENTITY_WIDTH = 260
const FIELD_ROW = 22

const edgeStyle = { stroke: '#7652c8', strokeWidth: 1.4 }
const marker = { type: MarkerType.ArrowClosed, color: '#7652c8' }
const labelStyle = { fontSize: 10, fill: '#24243a' }
const labelBgStyle = { fill: '#ffffff', fillOpacity: 0.92 }

// Generated labels are often full sentences; the details panel shows the full text.
function shortLabel(text: string | undefined): string | undefined {
  if (!text) return undefined
  return text.length > 32 ? `${text.slice(0, 30).trimEnd()}…` : text
}

function ComponentCard({ data }: NodeProps<ComponentNode>) {
  const { component, selected } = data
  return (
    <div
      className={`w-[240px] rounded-[12px] border bg-white p-3 shadow-card transition ${
        selected ? 'border-primary ring-4 ring-primary/15' : 'border-line'
      }`}
    >
      <Handle type="target" position={Position.Left} className="!bg-primary" />
      <p className="truncate font-display text-[13px] font-bold text-ink">{component.name}</p>
      <p className="mt-1 line-clamp-2 text-[11px] leading-snug text-muted">
        {component.responsibility}
      </p>
      {component.technologies.length > 0 ? (
        <div className="mt-2 flex flex-wrap gap-1">
          {component.technologies.slice(0, 4).map((technology) => (
            <span
              key={technology}
              className="rounded-full bg-teal-50 px-2 py-0.5 text-[10px] font-medium text-teal"
            >
              {technology}
            </span>
          ))}
        </div>
      ) : null}
      <Handle type="source" position={Position.Right} className="!bg-primary" />
    </div>
  )
}

function EntityCard({ data }: NodeProps<EntityNode>) {
  const { entity, selected } = data
  return (
    <div
      className={`w-[260px] overflow-hidden rounded-[12px] border bg-white shadow-card ${
        selected ? 'border-primary ring-4 ring-primary/15' : 'border-line'
      }`}
    >
      <Handle type="target" position={Position.Left} className="!bg-primary" />
      <div className="bg-gradient-to-r from-primary to-teal px-3 py-2">
        <p className="truncate font-display text-[13px] font-bold text-white">{entity.name}</p>
      </div>
      <ul className="divide-y divide-line">
        {entity.fields.map((field) => (
          <li
            key={field.name}
            className="flex h-[22px] items-center gap-1.5 px-3 text-[11px]"
            title={field.constraints.join(', ') || undefined}
          >
            {field.primary_key ? (
              <KeyRound className="h-3 w-3 shrink-0 text-warning" aria-label="Primary key" />
            ) : field.foreign_key ? (
              <Link2 className="h-3 w-3 shrink-0 text-info" aria-label="Foreign key" />
            ) : (
              <span className="w-3 shrink-0" />
            )}
            <span className="truncate font-medium text-ink">{field.name}</span>
            <span className="ml-auto truncate text-muted">
              {field.data_type}
              {field.nullable ? '' : ' · not null'}
            </span>
          </li>
        ))}
      </ul>
      <Handle type="source" position={Position.Right} className="!bg-primary" />
    </div>
  )
}

const nodeTypes = { component: ComponentCard, entity: EntityCard }

function Canvas({
  nodes,
  edges,
  onSelect,
  label,
}: {
  nodes: Node[]
  edges: Edge[]
  onSelect: (id: string | null) => void
  label: string
}) {
  return (
    <div
      className="h-[560px] overflow-hidden rounded-card border border-line bg-surface-muted"
      role="figure"
      aria-label={label}
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodeClick={(_event, node) => onSelect(node.id)}
        onPaneClick={() => onSelect(null)}
        // v13 styles follow the OS via light-dark(); this app is light-only.
        style={{ colorScheme: 'light' }}
        nodesConnectable={false}
        zoomOnScroll={false}
        preventScrolling={false}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        minZoom={0.2}
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={20} color="#e3e0ef" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  )
}

export function ArchitectureDiagram({
  model,
  selectedId,
  onSelect,
}: {
  model: ArchitectureModel
  selectedId: string | null
  onSelect: (id: string | null) => void
}) {
  const { nodes, edges } = useMemo(() => {
    const ids = model.components.map((component) => component.id)
    const positions = layeredLayout(
      ids,
      model.connections.map((c) => [c.source_component_id, c.target_component_id]),
      { columnWidth: COMPONENT_WIDTH + 120, gap: 40, height: () => COMPONENT_HEIGHT },
    )
    const known = new Set(ids)
    return {
      nodes: model.components.map<ComponentNode>((component) => ({
        id: component.id,
        type: 'component',
        position: positions.get(component.id) ?? { x: 0, y: 0 },
        data: { component, selected: component.id === selectedId },
      })),
      edges: model.connections
        .filter((c) => known.has(c.source_component_id) && known.has(c.target_component_id))
        .map<Edge>((connection, index) => ({
          id: `c${index}`,
          source: connection.source_component_id,
          target: connection.target_component_id,
          label: shortLabel(connection.communication),
          style: edgeStyle,
          markerEnd: marker,
          labelStyle,
          labelBgStyle,
        })),
    }
  }, [model, selectedId])

  return (
    <Canvas
      nodes={nodes}
      edges={edges}
      onSelect={onSelect}
      label="Architecture component diagram"
    />
  )
}

export function ErDiagram({
  model,
  selectedId,
  onSelect,
}: {
  model: DatabaseModel
  selectedId: string | null
  onSelect: (id: string | null) => void
}) {
  const { nodes, edges } = useMemo(() => {
    const resolve = entityKeyResolver(model.entities)
    const links: Array<{ source: string; target: string; label: string }> = []
    const linked = new Set<string>()
    for (const relationship of model.relationships) {
      const source = resolve(relationship.source_entity)
      const target = resolve(relationship.target_entity)
      if (!source || !target) continue
      links.push({
        source,
        target,
        label: relationship.cardinality || relationship.relationship_type,
      })
      linked.add(`${source}|${target}`).add(`${target}|${source}`)
    }
    // Foreign keys not covered by an explicit relationship still get a line.
    for (const entity of model.entities) {
      for (const field of entity.fields) {
        const target = field.foreign_key ? resolve(field.foreign_key.split('.')[0]) : undefined
        if (!target || target === entity.name || linked.has(`${entity.name}|${target}`)) continue
        links.push({ source: entity.name, target, label: `FK ${field.name}` })
        linked.add(`${entity.name}|${target}`).add(`${target}|${entity.name}`)
      }
    }
    const fieldCount = new Map(model.entities.map((e) => [e.name, e.fields.length]))
    const positions = layeredLayout(
      model.entities.map((entity) => entity.name),
      links.map((link) => [link.target, link.source]),
      {
        columnWidth: ENTITY_WIDTH + 140,
        gap: 36,
        height: (id) => 40 + (fieldCount.get(id) ?? 0) * FIELD_ROW,
      },
    )
    return {
      nodes: model.entities.map<EntityNode>((entity) => ({
        id: entity.name,
        type: 'entity',
        position: positions.get(entity.name) ?? { x: 0, y: 0 },
        data: { entity, selected: entity.name === selectedId },
      })),
      edges: links.map<Edge>((link, index) => ({
        id: `r${index}`,
        source: link.source,
        target: link.target,
        label: shortLabel(link.label),
        style: edgeStyle,
        markerEnd: marker,
        labelStyle,
        labelBgStyle,
      })),
    }
  }, [model, selectedId])

  return (
    <Canvas nodes={nodes} edges={edges} onSelect={onSelect} label="Entity relationship diagram" />
  )
}
