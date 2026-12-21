import { request } from './client'
import type {
  KnowledgeCategory,
  TechnologyDetail,
  TechnologyList,
  TechnologyQuery,
} from './types'

export async function listCategories(): Promise<KnowledgeCategory[]> {
  const body = await request<{ items: KnowledgeCategory[] }>('/knowledge/categories')
  return body.items
}

export async function listTechnologyTypes(): Promise<string[]> {
  const body = await request<{ items: string[] }>('/knowledge/technology-types')
  return body.items
}

export async function listTechnologies(params: TechnologyQuery): Promise<TechnologyList> {
  const query = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  })
  if (params.q) query.set('q', params.q)
  if (params.categoryId) query.set('category_id', params.categoryId)
  if (params.technologyType) query.set('technology_type', params.technologyType)
  if (params.complexity) query.set('development_complexity', params.complexity)
  return request<TechnologyList>(`/knowledge/technologies?${query.toString()}`)
}

export async function getTechnology(slug: string): Promise<TechnologyDetail> {
  return request<TechnologyDetail>(`/knowledge/technologies/${encodeURIComponent(slug)}`)
}
