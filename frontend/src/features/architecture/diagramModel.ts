import type {
  ArchitectureComponent,
  ArchitectureConnection,
  DatabaseEntity,
  DatabaseField,
  DatabaseRelationship,
} from '@/api/types'
import { asArray, asBoolean, asRecord, asString } from '@/lib/coerce'

export type ArchitectureModel = {
  style: string | null
  components: ArchitectureComponent[]
  connections: ArchitectureConnection[]
  integrations: string[]
}

export type DatabaseModel = {
  technology: string | null
  entities: DatabaseEntity[]
  relationships: DatabaseRelationship[]
  indexes: string[]
  integrityRules: string[]
}

export type Point = { x: number; y: number }

function strings(value: unknown): string[] {
  return asArray(value).flatMap((item) => {
    const text = asString(item)
    return text ? [text] : []
  })
}

/** Reads a stored ARCHITECTURE_DESIGN result; null when it has no components. */
export function readArchitecture(generated: unknown): ArchitectureModel | null {
  const data = asRecord(generated)
  if (!data) return null
  const components = asArray(data.components).flatMap((item) => {
    const record = asRecord(item)
    const id = asString(record?.id)
    if (!record || !id) return []
    return [
      {
        id,
        name: asString(record.name) ?? id,
        responsibility: asString(record.responsibility) ?? '',
        technologies: strings(record.technologies),
      },
    ]
  })
  if (components.length === 0) return null
  const connections = asArray(data.connections).flatMap((item) => {
    const record = asRecord(item)
    const source = asString(record?.source_component_id)
    const target = asString(record?.target_component_id)
    if (!record || !source || !target) return []
    return [
      {
        source_component_id: source,
        target_component_id: target,
        communication: asString(record.communication) ?? '',
        data_flow: asString(record.data_flow) ?? '',
      },
    ]
  })
  return {
    style: asString(data.architectural_style),
    components,
    connections,
    integrations: strings(data.external_integrations),
  }
}

/** Reads a stored DATABASE_DESIGN result; null when it has no entities. */
export function readDatabase(generated: unknown): DatabaseModel | null {
  const data = asRecord(generated)
  if (!data) return null
  const entities = asArray(data.entities).flatMap((item) => {
    const record = asRecord(item)
    const name = asString(record?.name)
    if (!record || !name) return []
    const fields: DatabaseField[] = asArray(record.fields).flatMap((raw) => {
      const field = asRecord(raw)
      const fieldName = asString(field?.name)
      if (!field || !fieldName) return []
      return [
        {
          name: fieldName,
          data_type: asString(field.data_type) ?? '',
          nullable: asBoolean(field.nullable) ?? true,
          primary_key: asBoolean(field.primary_key) ?? false,
          foreign_key: asString(field.foreign_key),
          constraints: strings(field.constraints),
        },
      ]
    })
    return [{ name, purpose: asString(record.purpose) ?? '', fields }]
  })
  if (entities.length === 0) return null
  const relationships = asArray(data.relationships).flatMap((item) => {
    const record = asRecord(item)
    const source = asString(record?.source_entity)
    const target = asString(record?.target_entity)
    if (!record || !source || !target) return []
    return [
      {
        source_entity: source,
        target_entity: target,
        relationship_type: asString(record.relationship_type) ?? '',
        cardinality: asString(record.cardinality) ?? '',
      },
    ]
  })
  return {
    technology: asString(data.database_technology),
    entities,
    relationships,
    indexes: strings(data.indexes),
    integrityRules: strings(data.data_integrity_rules),
  }
}

/**
 * Left-to-right layered layout: a node's column is the longest path to it
 * from a node without incoming edges. Cycles are cut by capping the depth at
 * the node count, so every node gets a finite column. Rows stack within a
 * column using each node's height.
 */
export function layeredLayout(
  ids: string[],
  edges: Array<[string, string]>,
  options: { columnWidth: number; gap: number; height: (id: string) => number },
): Map<string, Point> {
  const known = new Set(ids)
  const valid = edges.filter(
    ([source, target]) => known.has(source) && known.has(target) && source !== target,
  )
  const depth = new Map(ids.map((id) => [id, 0]))
  for (let pass = 0; pass < ids.length; pass += 1) {
    let changed = false
    for (const [source, target] of valid) {
      const next = Math.min((depth.get(source) ?? 0) + 1, ids.length - 1)
      if (next > (depth.get(target) ?? 0)) {
        depth.set(target, next)
        changed = true
      }
    }
    if (!changed) break
  }
  const columnY = new Map<number, number>()
  const positions = new Map<string, Point>()
  for (const id of ids) {
    const column = depth.get(id) ?? 0
    const y = columnY.get(column) ?? 0
    positions.set(id, { x: column * options.columnWidth, y })
    columnY.set(column, y + options.height(id) + options.gap)
  }
  return positions
}

/** Case-insensitive lookup so "Order" and "orders" style mismatches still link. */
export function entityKeyResolver(entities: DatabaseEntity[]) {
  const byKey = new Map<string, string>()
  for (const entity of entities) {
    const key = entity.name.toLowerCase()
    byKey.set(key, entity.name)
    byKey.set(key.replace(/s$/, ''), entity.name)
  }
  return (name: string): string | undefined => {
    const key = name.trim().toLowerCase()
    return byKey.get(key) ?? byKey.get(key.replace(/s$/, ''))
  }
}
