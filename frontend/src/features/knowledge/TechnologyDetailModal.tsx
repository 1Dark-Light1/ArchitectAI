import { useQuery } from '@tanstack/react-query'
import { ExternalLink } from 'lucide-react'

import * as knowledgeApi from '@/api/knowledge'
import { queryKeys } from '@/api/queryKeys'
import type { TechnologyDetail } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatDate, humanizeEnum } from '@/lib/format'

type Props = {
  slug: string | null
  onClose: () => void
}

export function TechnologyDetailModal({ slug, onClose }: Props) {
  const detail = useQuery({
    queryKey: queryKeys.knowledgeTechnology(slug ?? ''),
    queryFn: () => knowledgeApi.getTechnology(slug as string),
    enabled: Boolean(slug),
  })
  const technology = detail.data

  return (
    <Modal
      open={Boolean(slug)}
      onClose={onClose}
      wide
      title={technology?.name ?? 'Technology'}
      description={
        technology
          ? `${technology.category_name} · ${technology.technology_type}`
          : undefined
      }
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          Close
        </Button>
      }
    >
      {detail.isLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-5/6" />
          <Skeleton className="h-3 w-2/3" />
        </div>
      ) : detail.isError ? (
        <p role="alert" className="text-[13px] text-danger">
          {detail.error instanceof Error
            ? detail.error.message
            : 'Could not load this technology.'}
        </p>
      ) : technology ? (
        <TechnologyBody technology={technology} />
      ) : null}
    </Modal>
  )
}

function TechnologyBody({ technology }: { technology: TechnologyDetail }) {
  return (
    <div className="space-y-5 text-[13px]">
      <p className="leading-relaxed text-ink">{technology.description}</p>
      <div className="flex flex-wrap gap-1.5">
        {technology.development_complexity ? (
          <Badge>{humanizeEnum(technology.development_complexity)} complexity</Badge>
        ) : null}
        {technology.license_type ? <Badge>{technology.license_type}</Badge> : null}
        <Badge tone={technology.info_status === 'VERIFIED' ? 'success' : 'neutral'}>
          {humanizeEnum(technology.info_status)}
        </Badge>
        {technology.aliases.map((alias) => (
          <Badge key={alias} tone="primary">
            {alias}
          </Badge>
        ))}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <TextList title="Use cases" items={technology.use_cases} />
        <TextList title="Features" items={technology.features} />
        <TextList title="Advantages" items={technology.advantages} />
        <TextList title="Disadvantages" items={technology.disadvantages} />
        <TextList title="Limitations" items={technology.limitations} />
      </div>

      {technology.relations.length > 0 ? (
        <section>
          <h3 className="mb-2 text-[12px] font-semibold text-ink">Relations</h3>
          <ul className="divide-y divide-line rounded-[12px] border border-line">
            {technology.relations.map((relation, index) => (
              <li key={`${relation.technology.slug}-${index}`} className="px-3 py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[12px] text-muted">
                    {relation.direction === 'outgoing' ? 'This' : relation.technology.name}
                  </span>
                  <Badge tone="info">{humanizeEnum(relation.relation_type)}</Badge>
                  <span className="text-[12px] font-medium text-ink">
                    {relation.direction === 'outgoing' ? relation.technology.name : 'this'}
                  </span>
                  {relation.compatibility_level ? (
                    <Badge>{humanizeEnum(relation.compatibility_level)}</Badge>
                  ) : null}
                </div>
                {relation.description ? (
                  <p className="mt-1 text-[12px] text-muted">{relation.description}</p>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {technology.versions.length > 0 ? (
        <section>
          <h3 className="mb-2 text-[12px] font-semibold text-ink">Versions</h3>
          <ul className="flex flex-wrap gap-1.5">
            {technology.versions.map((version) => (
              <li key={version.version_number}>
                <Badge
                  tone={
                    version.is_deprecated
                      ? 'danger'
                      : version.is_recommended
                        ? 'success'
                        : 'neutral'
                  }
                >
                  {version.version_number}
                  {version.release_date ? ` · ${formatDate(version.release_date)}` : ''}
                </Badge>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {technology.documentation.length > 0 || technology.source_url ? (
        <section>
          <h3 className="mb-2 text-[12px] font-semibold text-ink">Documentation</h3>
          <ul className="space-y-1">
            {technology.documentation.map((doc) => (
              <li key={doc.url}>
                <ExternalAnchor href={doc.url}>{doc.title}</ExternalAnchor>
              </li>
            ))}
            {technology.source_url &&
            !technology.documentation.some((doc) => doc.url === technology.source_url) ? (
              <li>
                <ExternalAnchor href={technology.source_url}>Source</ExternalAnchor>
              </li>
            ) : null}
          </ul>
        </section>
      ) : null}

      <p className="text-[11px] text-muted">
        Last verified: {formatDate(technology.last_verified_at)} · updated{' '}
        {formatDate(technology.updated_at)}
      </p>
    </div>
  )
}

function TextList({ title, items }: { title: string; items: unknown[] }) {
  const texts = items.filter((item): item is string => typeof item === 'string')
  if (texts.length === 0) return null
  return (
    <section>
      <h3 className="mb-1.5 text-[12px] font-semibold text-ink">{title}</h3>
      <ul className="list-disc space-y-1 pl-4 text-[12px] text-muted">
        {texts.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </section>
  )
}

function ExternalAnchor({ href, children }: { href: string; children: string }) {
  // Catalog URLs are data: only http(s) links are rendered as anchors.
  if (!/^https?:\/\//i.test(href)) return <span className="text-[12px]">{children}</span>
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="inline-flex items-center gap-1 text-[12px] font-medium text-primary hover:text-primary-600"
    >
      {children}
      <ExternalLink className="h-3 w-3" aria-hidden="true" />
    </a>
  )
}
