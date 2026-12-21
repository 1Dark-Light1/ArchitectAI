import { describe, expect, it } from 'vitest'

import {
  entityKeyResolver,
  layeredLayout,
  readArchitecture,
  readDatabase,
} from './diagramModel'

const options = { columnWidth: 100, gap: 10, height: () => 50 }

describe('layeredLayout', () => {
  it('places nodes in columns by longest incoming path', () => {
    const positions = layeredLayout(
      ['a', 'b', 'c', 'd'],
      [
        ['a', 'b'],
        ['b', 'c'],
        ['a', 'c'],
      ],
      options,
    )
    expect(positions.get('a')).toEqual({ x: 0, y: 0 })
    expect(positions.get('d')).toEqual({ x: 0, y: 60 })
    expect(positions.get('b')).toEqual({ x: 100, y: 0 })
    expect(positions.get('c')).toEqual({ x: 200, y: 0 })
  })

  it('terminates on cycles and ignores unknown or self edges', () => {
    const positions = layeredLayout(
      ['a', 'b'],
      [
        ['a', 'b'],
        ['b', 'a'],
        ['a', 'a'],
        ['a', 'ghost'],
      ],
      options,
    )
    expect(positions.size).toBe(2)
    for (const point of positions.values()) {
      expect(point.x).toBeLessThanOrEqual(100)
    }
  })
})

describe('readArchitecture', () => {
  it('keeps valid components and connections and skips malformed ones', () => {
    const model = readArchitecture({
      architectural_style: 'Modular monolith',
      components: [
        { id: 'api', name: 'API', responsibility: 'HTTP', technologies: ['FastAPI', 3] },
        { name: 'no id' },
      ],
      connections: [
        { source_component_id: 'web', target_component_id: 'api', communication: 'HTTPS' },
        { source_component_id: 'api' },
      ],
    })
    expect(model?.style).toBe('Modular monolith')
    expect(model?.components).toEqual([
      { id: 'api', name: 'API', responsibility: 'HTTP', technologies: ['FastAPI'] },
    ])
    expect(model?.connections).toHaveLength(1)
  })

  it('returns null for results without components', () => {
    expect(readArchitecture(null)).toBeNull()
    expect(readArchitecture({ components: [] })).toBeNull()
  })
})

describe('readDatabase', () => {
  it('normalises fields with safe defaults', () => {
    const model = readDatabase({
      database_technology: 'PostgreSQL',
      entities: [{ name: 'User', fields: [{ name: 'id', primary_key: true }, { bad: 1 }] }],
      relationships: [{ source_entity: 'Order', target_entity: 'User', cardinality: 'N:1' }],
    })
    expect(model?.entities[0].fields).toEqual([
      {
        name: 'id',
        data_type: '',
        nullable: true,
        primary_key: true,
        foreign_key: null,
        constraints: [],
      },
    ])
    expect(model?.relationships[0].cardinality).toBe('N:1')
    expect(readDatabase({ entities: [] })).toBeNull()
  })
})

describe('entityKeyResolver', () => {
  it('matches entity names case-insensitively and across plural forms', () => {
    const resolve = entityKeyResolver([
      { name: 'Order', purpose: '', fields: [] },
      { name: 'users', purpose: '', fields: [] },
    ])
    expect(resolve('orders')).toBe('Order')
    expect(resolve('User')).toBe('users')
    expect(resolve('Invoice')).toBeUndefined()
  })
})
