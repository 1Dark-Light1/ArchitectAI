import type { ValidationPayload } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { humanizeEnum } from '@/lib/format'
import { cn } from '@/lib/cn'

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function toneForCheck(status: string | undefined): 'success' | 'warning' | 'neutral' {
  const value = (status ?? '').toLowerCase()
  if (value === 'clear') return 'success'
  if (value === 'issue_found') return 'warning'
  return 'neutral'
}

function toneForSeverity(
  severity: string | undefined,
): 'danger' | 'warning' | 'neutral' {
  const value = (severity ?? '').toLowerCase()
  if (value === 'blocking' || value === 'critical') return 'danger'
  if (value === 'non_blocking' || value === 'warning') return 'warning'
  return 'neutral'
}

function List({ items }: { items: string[] }) {
  if (items.length === 0) return null
  return (
    <ul className="space-y-1.5 text-[12px] leading-relaxed text-ink">
      {items.map((item, index) => (
        <li key={`${item}-${index}`} className="flex gap-2">
          <span aria-hidden="true" className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-primary/60" />
          <span>{item}</span>
        </li>
      ))}
    </ul>
  )
}

export function StageValidationView({
  validation,
}: {
  validation: ValidationPayload | null
}) {
  if (!validation) {
    return (
      <div className="rounded-[12px] border border-dashed border-line bg-surface-muted/30 px-4 py-6 text-center">
        <p className="text-[12px] font-medium text-ink">No validation report yet.</p>
        <p className="mt-1 text-[11px] text-muted">
          The validation substage has not produced a report for this revision.
        </p>
      </div>
    )
  }

  const checks = asArray(validation.checks)
  const findings = asArray(validation.findings)
  const warnings = (validation.warnings ?? []).filter(
    (item): item is string => typeof item === 'string',
  )
  const unresolvedWarnings = (validation.unresolved_warnings ?? []).filter(
    (item): item is string => typeof item === 'string',
  )
  const unresolvedAssumptions = (
    validation.unresolved_assumptions ?? []
  ).filter((item): item is string => typeof item === 'string')

  return (
    <div className="space-y-5">
      <section>
        <h3 className="font-display text-[14px] font-bold text-ink">Summary</h3>
        <p className="mt-1 text-[12px] leading-relaxed text-ink">
          {asString(validation.summary) ?? 'No summary provided.'}
        </p>
      </section>

      <section>
        <h3 className="font-display text-[14px] font-bold text-ink">Checks</h3>
        {checks.length === 0 ? (
          <p className="mt-2 text-[11px] text-muted">No checks provided.</p>
        ) : (
          <div className="mt-2 space-y-2">
            {checks.map((raw, index) => {
              const check =
                typeof raw === 'object' && raw !== null
                  ? (raw as Record<string, unknown>)
                  : {}
              const status = asString(check.status) ?? undefined
              const details = asString(check.details)
              return (
                <div
                  key={index}
                  className="rounded-[10px] border border-line px-3 py-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-[12px] font-medium text-ink">
                      {asString(check.area) ? humanizeEnum(asString(check.area) as string) : 'Review area'}
                    </p>
                    <Badge tone={toneForCheck(status)}>
                      {status ? humanizeEnum(status) : 'Unknown'}
                    </Badge>
                  </div>
                  {details ? (
                    <p className="mt-1 text-[11px] leading-relaxed text-muted">
                      {details}
                    </p>
                  ) : null}
                </div>
              )
            })}
          </div>
        )}
      </section>

      <section>
        <h3 className="font-display text-[14px] font-bold text-ink">Findings</h3>
        {findings.length === 0 ? (
          <p className="mt-2 text-[11px] text-muted">No findings.</p>
        ) : (
          <div className="mt-2 space-y-2">
            {findings.map((raw, index) => {
              const finding =
                typeof raw === 'object' && raw !== null
                  ? (raw as Record<string, unknown>)
                  : {}
              const severity = asString(finding.severity) ?? undefined
              const category = asString(finding.category)
              const related = asArray(finding.related_requirement_ids)
                .map((item) => asString(item))
                .filter((item): item is string => item !== null)
              return (
                <div
                  key={index}
                  className={cn(
                    'rounded-[10px] border px-3 py-2.5',
                    severity?.toLowerCase() === 'blocking'
                      ? 'border-danger/20 bg-danger-50/40'
                      : 'border-line',
                  )}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={toneForSeverity(severity)}>
                      {severity ? humanizeEnum(severity) : 'Unknown severity'}
                    </Badge>
                    {category ? (
                      <Badge tone="neutral">{humanizeEnum(category)}</Badge>
                    ) : null}
                  </div>
                  <p className="mt-1.5 text-[12px] leading-relaxed text-ink">
                    {asString(finding.description) ?? 'No description provided.'}
                  </p>
                  {related.length > 0 ? (
                    <p className="mt-1 text-[10px] text-muted">
                      Related requirements: {related.join(', ')}
                    </p>
                  ) : null}
                </div>
              )
            })}
          </div>
        )}
      </section>

      {warnings.length > 0 ? (
        <section>
          <h3 className="font-display text-[14px] font-bold text-ink">Warnings</h3>
          <div className="mt-2">
            <List items={warnings} />
          </div>
        </section>
      ) : null}

      {unresolvedWarnings.length > 0 ? (
        <section>
          <h3 className="font-display text-[14px] font-bold text-ink">
            Unresolved warnings
          </h3>
          <div className="mt-2">
            <List items={unresolvedWarnings} />
          </div>
        </section>
      ) : null}

      {unresolvedAssumptions.length > 0 ? (
        <section>
          <h3 className="font-display text-[14px] font-bold text-ink">
            Unresolved assumptions
          </h3>
          <div className="mt-2">
            <List items={unresolvedAssumptions} />
          </div>
        </section>
      ) : null}

      <details className="rounded-[10px] border border-line bg-surface-muted/40 px-3 py-2">
        <summary className="cursor-pointer text-[11px] font-medium text-muted">
          Raw validation report
        </summary>
        <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words text-[11px] leading-relaxed text-ink">
          {JSON.stringify(validation, null, 2)}
        </pre>
      </details>
    </div>
  )
}
