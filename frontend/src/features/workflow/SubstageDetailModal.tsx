import type { SubstageAttempt, SubstageValidation } from '@/api/types'
import { Badge, StatusBadge } from '@/components/ui/Badge'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatDateTime, formatNumber, humanizeEnum } from '@/lib/format'
import { useSubstageDetail } from './hooks'

function Validation({ validation }: { validation: SubstageValidation }) {
  return (
    <div className="space-y-4">
      <section>
        <h3 className="text-[12px] font-semibold text-ink">Checks</h3>
        {validation.checks.length === 0 ? (
          <p className="mt-1 text-[11px] text-muted">No checks.</p>
        ) : (
          <div className="mt-2 space-y-2">
            {validation.checks.map((check, index) => (
              <div
                key={index}
                className="rounded-[10px] border border-line px-3 py-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[11px] font-medium text-ink">
                    {humanizeEnum(check.area)}
                  </p>
                  <Badge tone="neutral">{humanizeEnum(check.status)}</Badge>
                </div>
                {check.details ? (
                  <p className="mt-1 text-[11px] text-muted">{check.details}</p>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </section>
      <section>
        <h3 className="text-[12px] font-semibold text-ink">Findings</h3>
        {validation.findings.length === 0 ? (
          <p className="mt-1 text-[11px] text-muted">No findings.</p>
        ) : (
          <div className="mt-2 space-y-2">
            {validation.findings.map((finding, index) => (
              <div
                key={index}
                className="rounded-[10px] border border-line px-3 py-2"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="warning">{humanizeEnum(finding.severity)}</Badge>
                  <Badge tone="neutral">
                    {humanizeEnum(finding.finding_type)}
                  </Badge>
                  {finding.is_resolved ? (
                    <Badge tone="success">Resolved</Badge>
                  ) : null}
                </div>
                <p className="mt-1.5 text-[11px] leading-relaxed text-ink">
                  {finding.message}
                </p>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}

export function SubstageDetailModal({
  runId,
  stageKey,
  attempt,
  onClose,
}: {
  runId: string
  stageKey: string
  attempt: SubstageAttempt
  onClose: () => void
}) {
  const detail = useSubstageDetail(runId, stageKey, {
    substageKey: attempt.substage_key,
    revision: attempt.execution_revision,
    attemptNumber: attempt.attempt_number,
  })

  return (
    <Modal
      open
      onClose={onClose}
      title={`${humanizeEnum(attempt.substage_key)} attempt`}
      description={`Revision ${attempt.execution_revision} · Attempt ${attempt.attempt_number}`}
    >
      {detail.isLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-5 w-1/2" />
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : detail.isError ? (
        <div className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger">
          Could not load this substage attempt.
        </div>
      ) : detail.data ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={detail.data.status} />
            {detail.data.is_current_revision ? (
              <Badge tone="primary">Current revision</Badge>
            ) : null}
          </div>
          <dl className="grid gap-3 text-[12px] sm:grid-cols-2">
            <div>
              <dt className="text-[11px] text-muted">Started</dt>
              <dd className="mt-0.5 text-ink">
                {formatDateTime(detail.data.started_at)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-muted">Completed</dt>
              <dd className="mt-0.5 text-ink">
                {formatDateTime(detail.data.completed_at)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-muted">Duration</dt>
              <dd className="mt-0.5 text-ink">
                {detail.data.duration_ms !== null
                  ? `${(detail.data.duration_ms / 1000).toFixed(2)} s`
                  : 'Not reported'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-muted">Usage requests</dt>
              <dd className="mt-0.5 text-ink">
                {formatNumber(detail.data.usage.requests)}
              </dd>
            </div>
          </dl>
          <div className="rounded-[10px] border border-line px-3 py-2.5">
            <p className="text-[11px] font-medium text-ink">Substage usage</p>
            <dl className="mt-2 grid grid-cols-2 gap-3 text-[11px]">
              <div>
                <dt className="text-muted">Input tokens</dt>
                <dd className="mt-0.5 tabular-nums text-ink">
                  {formatNumber(detail.data.usage.token.input_tokens)}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Output tokens</dt>
                <dd className="mt-0.5 tabular-nums text-ink">
                  {formatNumber(detail.data.usage.token.output_tokens)}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Estimated cost</dt>
                <dd className="mt-0.5 tabular-nums text-ink">
                  {detail.data.usage.cost.estimated_cost_usd === null
                    ? 'Not reported'
                    : `$${detail.data.usage.cost.estimated_cost_usd.toFixed(4)}`}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Actual cost</dt>
                <dd className="mt-0.5 text-ink">Not reported</dd>
              </div>
            </dl>
          </div>
          {detail.data.error_message ? (
            <div className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[11px] text-danger">
              {detail.data.error_code ? `${detail.data.error_code}: ` : ''}
              {detail.data.error_message}
            </div>
          ) : null}
          {detail.data.validation ? (
            <Validation validation={detail.data.validation} />
          ) : null}
          {detail.data.raw_response ? (
            <details className="rounded-[10px] border border-line bg-surface-muted/40 px-3 py-2">
              <summary className="cursor-pointer text-[11px] font-medium text-muted">
                Raw model response
              </summary>
              <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words text-[11px] leading-relaxed text-ink">
                {detail.data.raw_response}
              </pre>
            </details>
          ) : (
            <p className="text-[11px] text-muted">
              No raw model response was stored for this attempt.
            </p>
          )}
        </div>
      ) : null}
    </Modal>
  )
}
