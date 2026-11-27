import { ChevronDown, Search } from 'lucide-react'
import { Collapsible } from 'radix-ui'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { StatusBadge, type StatusTone } from '../../shared/ui/StatusBadge'
import { causeLabels, type Rca } from './RcaApi'
import { RcaRating } from './RcaRating'

const confidenceTone: Record<Rca['confidence'], StatusTone> = {
  high: 'positive',
  medium: 'warning',
  low: 'neutral',
}

type Props = {
  rca: Rca | undefined
  unavailable: boolean
  /** Open the evidence list from the start, where there's room for it. */
  evidenceOpen?: boolean
}

/**
 * The root-cause analysis of one confirmed verdict. `rca` is undefined while
 * the RCA service hasn't investigated it yet, and `unavailable` is set when the
 * RCA service can't be reached, so neither looks like a finished analysis.
 */
export function RcaPanel({ rca, unavailable, evidenceOpen = false }: Props) {
  const formatTime = useFormatTime()

  if (!rca) {
    return (
      <p className="flex items-center gap-2 text-xs text-ink-muted">
        <Search aria-hidden="true" size={16} strokeWidth={1.5} />
        {unavailable ? 'Root-cause analysis is unavailable right now.' : 'Investigating the root cause…'}
      </p>
    )
  }

  // The summary is a headline, then one "- " line per finding.
  const [headline, ...findings] = rca.summary.split('\n').map((line) => line.replace(/^- /, '').trim()).filter(Boolean)
  return (
    <section aria-label="Root cause">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
        <span className="font-semibold text-ink">{causeLabels[rca.likely_cause]}</span>
        <StatusBadge tone={confidenceTone[rca.confidence]}>{rca.confidence} confidence</StatusBadge>
      </div>
      <p className="mt-3 text-base font-semibold leading-6 text-ink">{headline}</p>
      {findings.length > 0 ? (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-ink-muted">
          {findings.map((finding) => <li key={finding}>{finding}</li>)}
        </ul>
      ) : null}
      <p className="mt-2 text-sm text-ink">
        <span className="font-semibold">Suggested action: </span>
        {rca.suggested_action}
      </p>
      <RcaRating key={rca.id} rca={rca} />
      {rca.peers_at_risk.length > 0 ? (
        <p className="mt-1 text-xs text-ink-muted">
          Peers at risk:{' '}
          {rca.peers_at_risk.map((peer, index) => (
            <span key={peer}>
              {index > 0 ? ', ' : ''}
              <Link className="cursor-pointer text-ink-muted underline hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" to={`/metrics?host=${encodeURIComponent(peer)}`}>{peer}</Link>
            </span>
          ))}
        </p>
      ) : null}
      <Collapsible.Root className="mt-3 text-xs" defaultOpen={evidenceOpen}>
        <Collapsible.Trigger className="group flex cursor-pointer items-center gap-1 rounded-sm font-semibold text-ink-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring">
          <ChevronDown aria-hidden="true" size={16} strokeWidth={1.5} className="-rotate-90 group-data-[state=open]:rotate-0" />
          Evidence ({rca.evidence.length})
        </Collapsible.Trigger>
        <Collapsible.Content>
        <ul className="mt-2 divide-y divide-rule">
          {rca.evidence.map((item) => (
            <li key={item.id} className="py-2">
              <div className="flex flex-wrap items-center gap-2 text-ink-muted">
                <span className="font-mono">[{item.id}]</span>
                <span>{item.reference}</span>
                <span>{formatTime(item.observed_at)}</span>
              </div>
              <p className="mt-1 text-ink-muted">{item.value}</p>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-ink-muted">
          {rca.source === 'llm' ? 'Summary written by a language model' : 'Summary built from the evidence alone'}; every sentence cites its evidence.
        </p>
        </Collapsible.Content>
      </Collapsible.Root>
    </section>
  )
}
