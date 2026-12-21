import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, Play } from 'lucide-react'

import { ApiError } from '@/api/errors'
import type { KnowledgeMode, Project } from '@/api/types'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { buttonClasses } from '@/components/ui/buttonStyles'
import { Field, Select } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { useToast } from '@/components/ui/toastContext'
import { useProjects } from '@/features/projects/hooks'
import { useSystemInfo } from '@/features/settings/useSystemInfo'
import { isActiveRunStatus, useStartRun } from './hooks'

type StartRunModalProps = {
  project?: Project
  onClose: () => void
}

type ApprovalMode = 'AUTOMATIC' | 'MANUAL'

function newIdempotencyKey(): string {
  if (
    typeof crypto !== 'undefined' &&
    typeof crypto.randomUUID === 'function'
  ) {
    return crypto.randomUUID()
  }
  return `start-${Date.now()}-${Math.random().toString(36).slice(2)}`
}

function startKeyStorage(projectId: string): string {
  return `architectai.start-run.idempotency.v1.${projectId}`
}

function activeRunIdFrom(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null
  if (error.code !== 'active_run_exists') return null
  const details = error.details
  if (
    typeof details === 'object' &&
    details !== null &&
    'run_id' in details &&
    typeof (details as { run_id?: unknown }).run_id === 'string'
  ) {
    return (details as { run_id: string }).run_id
  }
  return null
}

export function StartRunModal({ project: fixedProject, onClose }: StartRunModalProps) {
  const navigate = useNavigate()
  const { toast } = useToast()
  const projectsQuery = useProjects(undefined, !fixedProject)
  const startRun = useStartRun()
  const [selectedId, setSelectedId] = useState(fixedProject?.id ?? '')
  const systemInfo = useSystemInfo()
  const [chosenMode, setApprovalMode] = useState<ApprovalMode | null>(null)
  // Until the user picks one, follow the server's APPROVAL_MODE default.
  const approvalMode: ApprovalMode =
    chosenMode ?? (systemInfo.data?.approval_mode_default === 'MANUAL' ? 'MANUAL' : 'AUTOMATIC')
  const [knowledgeMode, setKnowledgeMode] = useState<KnowledgeMode>('baseline')
  const [error, setError] = useState<string | null>(null)
  const [activeRunId, setActiveRunId] = useState<string | null>(null)
  const keyRef = useRef<{ projectId: string; fingerprint: string; key: string } | null>(
    null,
  )

  const idempotencyKey = (projectId: string, mode: ApprovalMode) => {
    const fingerprint = JSON.stringify({ approvalMode: mode, knowledgeMode })
    const current = keyRef.current
    if (
      current &&
      current.projectId === projectId &&
      current.fingerprint === fingerprint
    ) {
      return current.key
    }
    try {
      const raw = window.localStorage.getItem(startKeyStorage(projectId))
      if (raw) {
        const stored = JSON.parse(raw) as {
          fingerprint?: string
          key?: string
        }
        if (stored.fingerprint === fingerprint && stored.key) {
          keyRef.current = { projectId, fingerprint, key: stored.key }
          return stored.key
        }
      }
    } catch {
      // Private mode/storage failure: keep the key in component state only.
    }
    const key = newIdempotencyKey()
    keyRef.current = { projectId, fingerprint, key }
    try {
      window.localStorage.setItem(
        startKeyStorage(projectId),
        JSON.stringify({ fingerprint, key }),
      )
    } catch {
      // In-memory key still protects this mounted modal.
    }
    return key
  }

  const clearIdempotencyKey = (projectId: string) => {
    keyRef.current = null
    try {
      window.localStorage.removeItem(startKeyStorage(projectId))
    } catch {
      // ignore storage failures
    }
  }

  const projects = fixedProject ? [fixedProject] : projectsQuery.data ?? []
  const project =
    fixedProject ??
    projects.find((item) => item.id === selectedId) ??
    projects[0]
  const hasDescription = Boolean(project?.description?.trim())
  const hasActiveRun = Boolean(
    project?.latest_run && isActiveRunStatus(project.latest_run.status),
  )
  const pending = startRun.isPending
  const canStart = Boolean(project && hasDescription && !hasActiveRun && !pending)

  const submit = async () => {
    if (!project || !canStart) return
    setError(null)
    setActiveRunId(null)
    try {
      const result = await startRun.mutateAsync({
        projectId: project.id,
        payload: { approval_mode: approvalMode, knowledge_mode: knowledgeMode },
        idempotencyKey: idempotencyKey(project.id, approvalMode),
      })
      clearIdempotencyKey(project.id)
      toast({
        title: 'Workflow run queued',
        description: 'The run was accepted and will start in the background.',
        tone: 'success',
      })
      onClose()
      navigate(`/workflow/${result.run_id}`)
    } catch (caught) {
      const runId = activeRunIdFrom(caught)
      setActiveRunId(runId)
      const definiteFailure =
        caught instanceof ApiError &&
        (caught.code === 'queue_unavailable' ||
          (caught.status !== 0 && caught.status < 500))
      if (definiteFailure) {
        // The server definitively rejected or failed this operation. Keep the
        // key only for network errors and ambiguous 5xx responses where the
        // run may still exist server-side.
        clearIdempotencyKey(project.id)
      }
      setError(
        caught instanceof ApiError
          ? caught.message
          : 'Could not start the workflow run. Please try again.',
      )
    }
  }

  return (
    <Modal
      open
      onClose={pending ? () => undefined : onClose}
      title="Start workflow run"
      description="Run the seven-stage workflow for a project. The latest project description is used."
    >
      {!fixedProject && projectsQuery.isLoading ? (
        <p className="py-6 text-center text-[12px] text-muted">
          Loading projects…
        </p>
      ) : !fixedProject && projectsQuery.isError ? (
        <div className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-3">
          <p className="flex items-center gap-2 text-[12px] text-danger">
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            Could not load projects.
          </p>
          <Button
            variant="secondary"
            size="sm"
            className="mt-3"
            onClick={() => void projectsQuery.refetch()}
          >
            Retry
          </Button>
        </div>
      ) : projects.length === 0 ? (
        <div className="rounded-[12px] border border-dashed border-line bg-surface-muted/30 px-4 py-6 text-center">
          <p className="text-[12px] font-medium text-ink">No projects yet</p>
          <p className="mt-1 text-[11px] text-muted">
            Create a project before starting a workflow.
          </p>
          <Link
            to="/projects"
            onClick={onClose}
            className={buttonClasses('secondary', 'sm', 'mt-4')}
          >
            Browse projects
          </Link>
        </div>
      ) : project ? (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            void submit()
          }}
        >
          {error ? (
            <div
              role="alert"
              className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger"
            >
              <p>{error}</p>
              {activeRunId ? (
                <Link
                  to={`/workflow/${activeRunId}`}
                  onClick={onClose}
                  className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium underline"
                >
                  Open active run
                </Link>
              ) : null}
            </div>
          ) : null}

          {!fixedProject ? (
            <Field label="Project" htmlFor="start-project">
              <Select
                id="start-project"
                value={project.id}
                onChange={(event) => setSelectedId(event.target.value)}
                disabled={pending}
              >
                {projects.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}

          <div className="rounded-[12px] border border-line bg-surface-muted/40 px-3.5 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-[12px] font-medium text-ink">{project.name}</p>
              <StatusBadge status={project.status} />
              {project.status === 'ARCHIVED' || project.status === 'COMPLETED' ? (
                <Badge tone="warning">Starting a new iteration</Badge>
              ) : null}
            </div>
            {hasDescription ? (
              <p className="mt-2 line-clamp-3 text-[11px] leading-relaxed text-muted">
                {project.description}
              </p>
            ) : (
              <div className="mt-2">
                <p className="text-[11px] leading-relaxed text-warning">
                  This project has no description. Add one before starting a run.
                </p>
                <Link
                  to={`/projects/${project.id}`}
                  onClick={onClose}
                  className="mt-1 inline-flex text-[11px] font-medium text-primary hover:text-primary-600"
                >
                  Edit project
                </Link>
              </div>
            )}
          </div>

          {hasActiveRun && project.latest_run ? (
            <div className="rounded-[10px] border border-warning/20 bg-warning-50 px-3 py-3">
              <p className="text-[12px] font-medium text-ink">
                This project already has an active run.
              </p>
              <p className="mt-1 text-[11px] text-muted">
                Finish or cancel the active workflow before starting another one.
              </p>
              <Link
                to={`/workflow/${project.latest_run.run_id}`}
                onClick={onClose}
                className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:text-primary-600"
              >
                Open active run
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
          ) : null}

          <Field
            label="Approval mode"
            htmlFor="start-approval-mode"
            hint="Manual runs pause after every stage for review."
          >
            <Select
              id="start-approval-mode"
              value={approvalMode}
              onChange={(event) =>
                setApprovalMode(event.target.value as ApprovalMode)
              }
              disabled={pending}
            >
              <option value="AUTOMATIC">Automatic</option>
              <option value="MANUAL">Manual</option>
            </Select>
          </Field>

          <Field
            label="Knowledge base"
            htmlFor="start-knowledge-mode"
            hint="Baseline uses no catalog. Retrieval and full catalog give Technology Selection recorded catalog evidence."
          >
            <Select
              id="start-knowledge-mode"
              value={knowledgeMode}
              onChange={(event) =>
                setKnowledgeMode(event.target.value as KnowledgeMode)
              }
              disabled={pending}
            >
              <option value="baseline">Baseline (no knowledge base)</option>
              <option value="retrieval">Retrieval (categories + search)</option>
              <option value="full_catalog">Full catalog (control)</option>
            </Select>
          </Field>

          <div className="flex justify-end gap-2 pt-1">
            <Button variant="secondary" onClick={onClose} disabled={pending}>
              Cancel
            </Button>
            <Button type="submit" loading={pending} disabled={!canStart}>
              <Play className="h-4 w-4" aria-hidden="true" />
              Start run
            </Button>
          </div>
        </form>
      ) : null}
    </Modal>
  )
}
