import { useState } from 'react'
import { Inbox, Plus } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Field, Input, Select, Textarea } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Progress } from '@/components/ui/Progress'
import { Skeleton } from '@/components/ui/Skeleton'
import { Tabs } from '@/components/ui/Tabs'
import { useToast } from '@/components/ui/toastContext'

const palette = [
  { name: 'Background', hex: '#F7F7FA' },
  { name: 'Surface', hex: '#FFFFFF' },
  { name: 'Primary', hex: '#7652C8' },
  { name: 'Primary 50', hex: '#F2EEFB' },
  { name: 'Blue', hex: '#5197D5' },
  { name: 'Teal', hex: '#43C6B0' },
  { name: 'Ink', hex: '#24243A' },
  { name: 'Muted', hex: '#77788A' },
  { name: 'Border', hex: '#E8E8EF' },
  { name: 'Success', hex: '#2FA37C' },
  { name: 'Warning', hex: '#D89A2B' },
  { name: 'Danger', hex: '#D0525F' },
]

const statuses = [
  'PENDING',
  'RUNNING',
  'COMPLETED',
  'NEEDS_REVIEW',
  'FAILED',
  'INVALIDATED',
  'CANCELLED',
]

export function DesignSystemPage() {
  const [tab, setTab] = useState('overview')
  const [modalOpen, setModalOpen] = useState(false)
  const { toast } = useToast()

  return (
    <div>
      <PageHeader
        title="Design system"
        description="Tokens and shared components used across the ArchitectAI workspace."
      />

      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Colour tokens</CardTitle>
            <CardDescription>
              Light palette only in this iteration.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {palette.map((colour) => (
                <div key={colour.name}>
                  <div
                    className="h-14 rounded-[10px] border border-line"
                    style={{ backgroundColor: colour.hex }}
                    aria-hidden="true"
                  />
                  <p className="mt-2 text-[11px] font-medium text-ink">
                    {colour.name}
                  </p>
                  <p className="text-[10px] tabular-nums text-muted">
                    {colour.hex}
                  </p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Typography</CardTitle>
            <CardDescription>Manrope for headings, Inter for UI.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="font-display text-[30px] font-bold leading-tight text-ink">
              Turn an idea into a technical plan
            </p>
            <p className="font-display text-[22px] font-bold text-ink">
              Project analysis
            </p>
            <p className="text-[14px] text-ink">
              Body text uses Inter at 14 px for comfortable reading in long
              technical results.
            </p>
            <p className="text-[12px] text-muted">
              Secondary text at 12 px is reserved for metadata and hints.
            </p>
            <code className="rounded-md bg-surface-muted px-2 py-1 font-mono text-[12px] text-ink">
              POST /api/v1/projects/&#123;id&#125;/runs
            </code>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Buttons</CardTitle>
            <CardDescription>Variants and sizes.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button>Primary action</Button>
              <Button variant="secondary">Secondary</Button>
              <Button variant="ghost">Ghost</Button>
              <Button variant="danger">Delete</Button>
              <Button loading>Working</Button>
              <Button disabled>Disabled</Button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm">
                <Plus className="h-4 w-4" aria-hidden="true" />
                Small
              </Button>
              <Button size="md">Medium</Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Status badges</CardTitle>
            <CardDescription>
              One vocabulary for runs, stages and approvals.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap items-center gap-2">
              {statuses.map((status) => (
                <StatusBadge key={status} status={status} />
              ))}
              <Badge tone="primary">Primary</Badge>
              <Badge tone="info" dot>
                Info
              </Badge>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Form controls</CardTitle>
            <CardDescription>
              Labels are always visible; hints and errors sit inline.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Project name" htmlFor="ds-name" hint="Max 255 characters.">
                <Input id="ds-name" placeholder="Student event platform" />
              </Field>
              <Field label="Approval mode" htmlFor="ds-mode">
                <Select id="ds-mode" defaultValue="MANUAL">
                  <option value="MANUAL">Manual</option>
                  <option value="AUTOMATIC">Automatic</option>
                </Select>
              </Field>
              <Field
                label="Description"
                htmlFor="ds-description"
                className="sm:col-span-2"
                error="A description is required."
              >
                <Textarea
                  id="ds-description"
                  placeholder="Describe the software project…"
                  defaultValue=""
                />
              </Field>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Tabs and progress</CardTitle>
            <CardDescription>
              Keyboard navigation with arrow keys.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <Tabs
              ariaLabel="Design system tabs"
              value={tab}
              onChange={setTab}
              items={[
                { value: 'overview', label: 'Overview' },
                { value: 'details', label: 'Details', count: 7 },
                { value: 'usage', label: 'Usage' },
              ]}
            />
            <p className="text-[12px] text-muted">
              Active tab: <span className="font-medium text-ink">{tab}</span>
            </p>
            <div className="grid gap-4 sm:grid-cols-3">
              <Progress value={35} label="Running" />
              <Progress value={72} tone="teal" label="Review" />
              <Progress value={100} tone="success" label="Completed" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Empty, loading and feedback</CardTitle>
            <CardDescription>
              Honest empty states and skeleton loading.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <EmptyState
              icon={Inbox}
              title="Nothing here yet"
              description="Empty states explain what will appear and how to proceed."
              className="py-8"
            />
            <div className="space-y-2">
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-4 w-1/2" />
              <Skeleton className="h-24 w-full" />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                onClick={() => setModalOpen(true)}
              >
                Open dialog
              </Button>
              <Button
                variant="secondary"
                onClick={() =>
                  toast({
                    title: 'Saved',
                    description: 'This is a design-system preview toast.',
                    tone: 'success',
                  })
                }
              >
                Show toast
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Confirm action"
        description="Dialogs are used for destructive or irreversible operations."
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => setModalOpen(false)}>Confirm</Button>
          </>
        }
      >
        <p className="text-[13px] text-muted">
          This preview confirms the dialog component behaves correctly.
        </p>
      </Modal>
    </div>
  )
}
