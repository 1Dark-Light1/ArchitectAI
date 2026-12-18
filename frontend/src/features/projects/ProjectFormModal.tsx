import { useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { ApiError, fieldErrors } from '@/api/errors'
import type { Project, ProjectStatus, ProjectUpdateInput } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Field, Input, Select, Textarea } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { useToast } from '@/components/ui/toastContext'
import { useCreateProject, useUpdateProject } from './hooks'

type ProjectFormModalProps = {
  mode: 'create' | 'edit'
  project?: Project
  onClose: () => void
}

const STATUS_OPTIONS: Array<{ value: ProjectStatus; label: string }> = [
  { value: 'ACTIVE', label: 'Active' },
  { value: 'ARCHIVED', label: 'Archived' },
  { value: 'COMPLETED', label: 'Completed' },
]

export function ProjectFormModal({
  mode,
  project,
  onClose,
}: ProjectFormModalProps) {
  const createProject = useCreateProject()
  const updateProject = useUpdateProject()
  const { toast } = useToast()
  const navigate = useNavigate()

  const [name, setName] = useState(mode === 'edit' ? project?.name ?? '' : '')
  const [description, setDescription] = useState(
    mode === 'edit' ? project?.description ?? '' : '',
  )
  const [status, setStatus] = useState<ProjectStatus>(() => {
    if (project?.status === 'ARCHIVED' || project?.status === 'COMPLETED') {
      return project.status
    }
    return 'ACTIVE'
  })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const pending = createProject.isPending || updateProject.isPending

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setFormError(null)
    setErrors({})

    const trimmedName = name.trim()
    const trimmedDescription = description.trim()
    if (!trimmedName) {
      setErrors({ name: 'A project name is required.' })
      setFormError('Please correct the highlighted fields.')
      return
    }
    if (!trimmedDescription) {
      setErrors({ description: 'A project description is required.' })
      setFormError('Please correct the highlighted fields.')
      return
    }

    try {
      if (mode === 'create') {
        const created = await createProject.mutateAsync({
          name: trimmedName,
          description: trimmedDescription,
        })
        toast({ title: 'Project created', tone: 'success' })
        onClose()
        navigate(`/projects/${created.id}`)
        return
      }
      if (!project) return
      const payload: ProjectUpdateInput = {}
      if (trimmedName !== project.name) payload.name = trimmedName
      if (trimmedDescription !== (project.description ?? '')) {
        payload.description = trimmedDescription
      }
      if (status !== project.status) payload.status = status
      if (Object.keys(payload).length === 0) {
        onClose()
        return
      }
      await updateProject.mutateAsync({ projectId: project.id, payload })
      toast({ title: 'Project updated', tone: 'success' })
      onClose()
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.message
          : 'Could not save the project. Please try again.'
      if (error instanceof ApiError) {
        const fieldMap = fieldErrors(error)
        if (Object.keys(fieldMap).length > 0) setErrors(fieldMap)
      }
      setFormError(message)
      toast({
        title:
          mode === 'create'
            ? 'Could not create project'
            : 'Could not update project',
        description: message,
        tone: 'error',
      })
    }
  }

  return (
    <Modal
      open
      onClose={pending ? () => undefined : onClose}
      title={mode === 'create' ? 'New project' : 'Edit project'}
      description={
        mode === 'create'
          ? 'Describe the project you want ArchitectAI to analyse.'
          : 'Update the project details. Changing the description creates a new description version.'
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {formError ? (
          <div
            role="alert"
            className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger"
          >
            {formError}
          </div>
        ) : null}
        <Field label="Project name" htmlFor="project-name" error={errors.name}>
          <Input
            id="project-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Student event platform"
            autoFocus
            disabled={pending}
          />
        </Field>
        <Field
          label="Description"
          htmlFor="project-description"
          hint="Include the target users, key features and important constraints."
          error={errors.description}
        >
          <Textarea
            id="project-description"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="Describe the software project…"
            disabled={pending}
          />
        </Field>
        {mode === 'edit' ? (
          <Field label="Status" htmlFor="project-status">
            <Select
              id="project-status"
              value={status}
              onChange={(event) => setStatus(event.target.value as ProjectStatus)}
              disabled={pending}
            >
              {STATUS_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <div className="flex justify-end gap-2 pt-1">
          <Button
            variant="secondary"
            onClick={onClose}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button type="submit" loading={pending}>
            {mode === 'create' ? 'Create project' : 'Save changes'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
