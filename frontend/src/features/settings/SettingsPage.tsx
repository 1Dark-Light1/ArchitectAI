import { LogOut, ShieldCheck } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/features/auth/authContext'
import { WorkflowSettingsCard } from './WorkflowSettingsCard'

const dateFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: 'medium',
  timeStyle: 'short',
})

function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  return dateFormatter.format(new Date(value))
}

export function SettingsPage() {
  const { user, logout } = useAuth()
  const fullName =
    [user?.first_name, user?.last_name].filter(Boolean).join(' ') ||
    user?.email ||
    'Account'

  return (
    <div>
      <PageHeader
        title="Settings"
        description="Account details, session information and the workflow configuration of this server."
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Account</CardTitle>
            <CardDescription>Signed-in profile from the API.</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex items-start gap-3 rounded-[12px] border border-line bg-surface-muted p-3">
              <div className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-primary-50 text-[12px] font-semibold text-primary">
                {fullName.slice(0, 1).toUpperCase()}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium text-ink">
                  {fullName}
                </p>
                <p className="truncate text-[11px] text-muted">{user?.email}</p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {(user?.roles ?? []).map((role) => (
                    <Badge key={role} tone="primary">
                      {role}
                    </Badge>
                  ))}
                </div>
              </div>
            </div>
            <dl className="mt-4 divide-y divide-line text-[12px]">
              <div className="flex items-center justify-between gap-4 py-2.5">
                <dt className="text-muted">Member since</dt>
                <dd className="font-medium text-ink">
                  {formatDate(user?.created_at)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-4 py-2.5">
                <dt className="text-muted">Last sign-in</dt>
                <dd className="font-medium text-ink">
                  {formatDate(user?.last_login_at)}
                </dd>
              </div>
            </dl>
            <div className="mt-3 flex items-start gap-2 rounded-[10px] border border-line bg-surface-muted px-3 py-2 text-[11px] text-muted">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
              Access is kept in memory; the refresh token is an HttpOnly cookie.
            </div>
            <Button
              variant="secondary"
              className="mt-4 w-full"
              onClick={() => void logout()}
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Sign out
            </Button>
          </CardContent>
        </Card>

        <WorkflowSettingsCard />
      </div>
    </div>
  )
}
