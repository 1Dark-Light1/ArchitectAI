import { useState } from 'react'
import type { ReactElement } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Coins,
  Cpu,
  Workflow,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { queryKeys } from '@/api/queryKeys'
import * as statisticsApi from '@/api/statistics'
import type { StatisticsRange } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/Card'
import { EmptyState } from '@/components/ui/EmptyState'
import { Skeleton } from '@/components/ui/Skeleton'
import { Tabs } from '@/components/ui/Tabs'
import { KpiCard } from '@/features/dashboard/KpiCard'
import { formatNumber, formatPercent } from '@/lib/format'
import { stageLabel } from '@/lib/stages'

const RANGES = [
  { value: '7d', label: '7 days' },
  { value: '30d', label: '30 days' },
  { value: '90d', label: '90 days' },
  { value: 'all', label: 'All time' },
]

const PRIMARY = '#7652c8'
const TEAL = '#43c6b0'
const DANGER = '#d0525f'

function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return `$${value < 0.01 && value > 0 ? value.toFixed(4) : value.toFixed(2)}`
}

function formatSeconds(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  if (value < 60) return `${value.toFixed(1)} s`
  return `${(value / 60).toFixed(1)} min`
}

export function StatisticsPage() {
  const [range, setRange] = useState<StatisticsRange>('30d')

  const overview = useQuery({
    queryKey: queryKeys.statisticsOverview(range),
    queryFn: () => statisticsApi.getStatisticsOverview(range),
  })
  const timeseries = useQuery({
    queryKey: queryKeys.statisticsTimeseries(range),
    queryFn: () => statisticsApi.getStatisticsTimeseries(range),
  })
  const stages = useQuery({
    queryKey: queryKeys.statisticsStages(range),
    queryFn: () => statisticsApi.getStatisticsStages(range),
  })
  const models = useQuery({
    queryKey: queryKeys.statisticsModels(range),
    queryFn: () => statisticsApi.getStatisticsModels(range),
  })

  const queries = [overview, timeseries, stages, models]
  const failed = queries.find((query) => query.isError)

  const header = (
    <PageHeader
      title="Statistics"
      description="Run history, token usage, estimated cost and stage performance for your projects."
      actions={
        <Tabs
          items={RANGES}
          value={range}
          onChange={(value) => setRange(value as StatisticsRange)}
          ariaLabel="Time range"
        />
      }
    />
  )

  if (failed) {
    return (
      <div>
        {header}
        <EmptyState
          icon={AlertTriangle}
          title="Could not load statistics"
          description={
            failed.error instanceof Error
              ? failed.error.message
              : 'The statistics API did not respond.'
          }
          action={
            <Button
              variant="secondary"
              onClick={() => queries.forEach((query) => void query.refetch())}
            >
              Retry
            </Button>
          }
        />
      </div>
    )
  }

  const data = overview.data
  const points = (timeseries.data?.points ?? []).map((point) => ({
    ...point,
    label: point.date.slice(5),
    tokens: (point.input_tokens ?? 0) + (point.output_tokens ?? 0),
    in_progress: Math.max(
      0,
      point.runs_total - point.runs_completed - point.runs_failed,
    ),
  }))
  const hasActivity = points.some((point) => point.runs_total > 0 || point.requests > 0)
  const tokens = data
    ? (data.usage.token.input_tokens ?? 0) + (data.usage.token.output_tokens ?? 0)
    : 0

  return (
    <div>
      {header}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {data ? (
          <>
            <KpiCard
              label="Workflow runs"
              value={formatNumber(data.runs.total)}
              hint={`${data.runs.completed} completed · ${data.runs.failed} failed · ${data.runs.active} active`}
              icon={Workflow}
            />
            <KpiCard
              label="Success rate"
              value={formatPercent(data.runs.success_rate)}
              hint={`Average duration ${formatSeconds(data.average_duration_seconds)}`}
              icon={CheckCircle2}
              tone="success"
            />
            <KpiCard
              label="LLM requests"
              value={formatNumber(data.usage.requests)}
              hint={`${formatNumber(tokens)} tokens (${data.usage.token.status})`}
              icon={Cpu}
              tone="blue"
            />
            <KpiCard
              label="Estimated cost"
              value={formatUsd(data.usage.cost.estimated_cost_usd)}
              hint={`Estimate is ${data.usage.cost.estimated_cost_status}; not an invoice`}
              icon={Coins}
              tone="teal"
            />
          </>
        ) : (
          Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-[118px] rounded-card" />
          ))
        )}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Runs per day</CardTitle>
            <CardDescription>Completed, failed and other runs by start date.</CardDescription>
          </CardHeader>
          <CardContent>
            <ChartArea loading={timeseries.isLoading} empty={!hasActivity}>
              <BarChart data={points}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e8e8ef" vertical={false} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={32} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="runs_completed" name="Completed" stackId="runs" fill={TEAL} />
                <Bar dataKey="runs_failed" name="Failed" stackId="runs" fill={DANGER} />
                <Bar dataKey="in_progress" name="Other" stackId="runs" fill={PRIMARY} />
              </BarChart>
            </ChartArea>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Tokens per day</CardTitle>
            <CardDescription>Provider-reported input and output tokens.</CardDescription>
          </CardHeader>
          <CardContent>
            <ChartArea loading={timeseries.isLoading} empty={!hasActivity}>
              <BarChart data={points}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e8e8ef" vertical={false} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} width={48} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="input_tokens" name="Input" stackId="t" fill={PRIMARY} />
                <Bar dataKey="output_tokens" name="Output" stackId="t" fill={TEAL} />
              </BarChart>
            </ChartArea>
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Stage performance</CardTitle>
            <CardDescription>Executions, outcomes and average duration per stage.</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            {stages.isLoading ? (
              <Skeleton className="h-40" />
            ) : (
              <table className="w-full text-left text-[12px]">
                <thead className="text-muted">
                  <tr>
                    <th className="py-2 font-medium">Stage</th>
                    <th className="py-2 text-right font-medium">Runs</th>
                    <th className="py-2 text-right font-medium">Completed</th>
                    <th className="py-2 text-right font-medium">Failed</th>
                    <th className="py-2 text-right font-medium">Avg time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {stages.data?.stages.map((stage) => (
                    <tr key={stage.stage_key}>
                      <td className="py-2 text-ink">{stageLabel(stage.stage_key)}</td>
                      <td className="py-2 text-right tabular-nums">{stage.executions}</td>
                      <td className="py-2 text-right tabular-nums text-success">
                        {stage.completed}
                      </td>
                      <td className="py-2 text-right tabular-nums text-danger">
                        {stage.failed}
                      </td>
                      <td className="py-2 text-right tabular-nums">
                        {formatSeconds(stage.average_duration_seconds)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Models</CardTitle>
            <CardDescription>Requests, tokens and estimated cost per model.</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            {models.isLoading ? (
              <Skeleton className="h-40" />
            ) : models.data?.models.length ? (
              <table className="w-full text-left text-[12px]">
                <thead className="text-muted">
                  <tr>
                    <th className="py-2 font-medium">Model</th>
                    <th className="py-2 text-right font-medium">Requests</th>
                    <th className="py-2 text-right font-medium">Tokens in / out</th>
                    <th className="py-2 text-right font-medium">Est. cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {models.data.models.map((model) => (
                    <tr key={`${model.provider}-${model.model_identifier}`}>
                      <td className="py-2 text-ink">
                        {model.display_name}
                        {model.fake_provider ? (
                          <Badge className="ml-2">fake</Badge>
                        ) : null}
                      </td>
                      <td className="py-2 text-right tabular-nums">{model.requests}</td>
                      <td className="py-2 text-right tabular-nums">
                        {formatNumber(model.input_tokens)} / {formatNumber(model.output_tokens)}
                      </td>
                      <td className="py-2 text-right tabular-nums">
                        {formatUsd(model.estimated_cost_usd)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="py-8 text-center text-[12px] text-muted">
                No LLM requests in this range.
              </p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function ChartArea({
  loading,
  empty,
  children,
}: {
  loading: boolean
  empty: boolean
  children: ReactElement
}) {
  if (loading) return <Skeleton className="h-60" />
  if (empty) {
    return (
      <div className="grid h-60 place-items-center text-center text-[12px] text-muted">
        <div>
          <BarChart3 className="mx-auto mb-2 h-5 w-5" aria-hidden="true" />
          No runs or LLM requests in this range.
        </div>
      </div>
    )
  }
  return (
    <div className="h-60">
      <ResponsiveContainer width="100%" height="100%">
        {children}
      </ResponsiveContainer>
    </div>
  )
}
