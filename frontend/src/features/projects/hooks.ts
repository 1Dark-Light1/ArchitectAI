import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import * as projectsApi from '@/api/projects'
import { queryKeys } from '@/api/queryKeys'
import type {
  ProjectUpdateInput,
  ProjectStatus,
} from '@/api/types'

export function useProjects(status?: ProjectStatus, enabled = true) {
  return useQuery({
    queryKey: queryKeys.projects,
    queryFn: () => projectsApi.listProjects({ limit: 200 }),
    enabled,
    select: (projects) =>
      status ? projects.filter((project) => project.status === status) : projects,
  })
}

export function useProject(projectId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.project(projectId ?? ''),
    queryFn: () => projectsApi.getProject(projectId as string),
    enabled: Boolean(projectId),
  })
}

export function useProjectRuns(projectId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.projectRuns(projectId ?? ''),
    queryFn: () => projectsApi.listProjectRuns(projectId as string),
    enabled: Boolean(projectId),
  })
}

export function useCreateProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: Parameters<typeof projectsApi.createProject>[0]) =>
      projectsApi.createProject(payload),
    onSuccess: (project) => {
      queryClient.setQueryData(queryKeys.project(project.id), project)
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects })
      void queryClient.invalidateQueries({ queryKey: queryKeys.statistics })
    },
  })
}

export function useUpdateProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      projectId,
      payload,
    }: {
      projectId: string
      payload: ProjectUpdateInput
    }) => projectsApi.updateProject(projectId, payload),
    onSuccess: (project) => {
      queryClient.setQueryData(queryKeys.project(project.id), project)
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects })
      void queryClient.invalidateQueries({ queryKey: queryKeys.statistics })
    },
  })
}

export function useDeleteProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (projectId: string) => projectsApi.deleteProject(projectId),
    onSuccess: (_result, projectId) => {
      queryClient.removeQueries({ queryKey: queryKeys.project(projectId) })
      queryClient.removeQueries({ queryKey: queryKeys.projectRuns(projectId) })
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects })
      void queryClient.invalidateQueries({ queryKey: queryKeys.statistics })
    },
  })
}
