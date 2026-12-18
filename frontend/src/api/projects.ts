import { request } from './client'
import type {
  Project,
  ProjectCreateInput,
  ProjectStatus,
  ProjectUpdateInput,
  RunListItem,
} from './types'

type ListProjectsParams = {
  status?: ProjectStatus
  limit?: number
  offset?: number
}

export async function listProjects(
  params: ListProjectsParams = {},
): Promise<Project[]> {
  const query = new URLSearchParams()
  if (params.status) query.set('status', params.status)
  if (params.limit !== undefined) query.set('limit', String(params.limit))
  if (params.offset !== undefined) query.set('offset', String(params.offset))
  const suffix = query.toString()
  return request<Project[]>(`/projects${suffix ? `?${suffix}` : ''}`)
}

export async function getProject(projectId: string): Promise<Project> {
  return request<Project>(`/projects/${projectId}`)
}

export async function createProject(
  payload: ProjectCreateInput,
): Promise<Project> {
  return request<Project>('/projects', { method: 'POST', body: payload })
}

export async function updateProject(
  projectId: string,
  payload: ProjectUpdateInput,
): Promise<Project> {
  return request<Project>(`/projects/${projectId}`, {
    method: 'PATCH',
    body: payload,
  })
}

export async function deleteProject(projectId: string): Promise<void> {
  await request<void>(`/projects/${projectId}`, { method: 'DELETE' })
}

export async function listProjectRuns(
  projectId: string,
  limit = 50,
): Promise<RunListItem[]> {
  return request<RunListItem[]>(
    `/projects/${projectId}/runs?limit=${limit}`,
  )
}
