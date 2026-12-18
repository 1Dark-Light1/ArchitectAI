import { useState } from 'react'

import { ApiError } from '@/api/errors'
import type { Project } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { useToast } from '@/components/ui/toastContext'
import { useDeleteProject } from './hooks'

type DeleteProjectDialogProps = {
  project: Project
  onClose: () => void
  onDeleted?: () => void
}

export function DeleteProjectDialog({
  project,
  onClose,
  onDeleted,
}: DeleteProjectDialogProps) {
  const deleteProject = useDeleteProject()
  const { toast } = useToast()
  const [error, setError] = useState<string | null>(null)

  const confirm = async () => {
    setError(null)
    try {
      await deleteProject.mutateAsync(project.id)
      toast({ title: 'Project deleted', tone: 'success' })
      onClose()
      onDeleted?.()
    } catch (caught) {
      const message =
        caught instanceof ApiError
          ? caught.message
          : 'Could not delete the project. Please try again.'
      setError(message)
      toast({
        title: 'Could not delete project',
        description: message,
        tone: 'error',
      })
    }
  }

  return (
    <Modal
      open
      onClose={deleteProject.isPending ? () => undefined : onClose}
      title="Delete project"
      description={`“${project.name}” will be removed from your workspace.`}
      footer={
        <>
          <Button
            variant="secondary"
            onClick={onClose}
            disabled={deleteProject.isPending}
          >
            Cancel
          </Button>
          <Button
            variant="danger"
            loading={deleteProject.isPending}
            onClick={() => void confirm()}
          >
            Delete project
          </Button>
        </>
      }
    >
      <p className="text-[13px] leading-relaxed text-muted">
        The project and its run history are hidden from your workspace. This
        action cannot be undone from the interface.
      </p>
      {error ? (
        <div
          role="alert"
          className="mt-3 rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger"
        >
          {error}
        </div>
      ) : null}
    </Modal>
  )
}
