import { ArrowDown, ArrowUp, Gavel, Search, X } from 'lucide-react'
import { useCallback } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { useNow } from '../../shared/lib/UseNow'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { Banner } from '../../shared/ui/Banner'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { Select } from '../../shared/ui/Select'
import { EmptyState, ErrorState, LoadingState } from '../../shared/ui/States'
import { LabelQueue } from './components/LabelQueue'
import { SimulatedBadge } from './components/SimulatedBadge'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { causeLabels, fetchRcas } from '../rca/RcaApi'
import { useAuthStore } from '../auth/AuthStore'
import { fetchIncidents, type Incident } from './JudgeApi'
import { ownerMatches } from './OwnerFilter'
import { isSnoozed, needsOwner } from './Snooze'

// Every filter lives in the URL, so a filtered view survives a reload and can be shared.
const filterOptions = {
  status: [
    { value: 'all', label: 'Open and resolved' },
    { value: 'open', label: 'Open' },
    { value: 'resolved', label: 'Resolved' },
    // Not a status: swaps the table for the list of resolved, confirmed incidents that still need a label.
    { value: 'needs-label', label: 'Needs a label' },
  ],
  severity: [
    { value: 'all', label: 'Any severity' },
    { value: 'confirmed', label: 'Confirmed' },
    { value: 'inconclusive', label: 'Inconclusive' },
  ],
  owner: [
    { value: 'all', label: 'Any owner' },
    { value: 'unowned', label: 'Unacknowledged' },
    { value: 'owned', label: 'Acknowledged' },
    { value: 'mine', label: 'Mine' },
  ],
  source: [
    { value: 'all', label: 'All sources' },
    { value: 'detection', label: 'Detection' },
    { value: 'prediction', label: 'Prediction' },
    { value: 'forecasting', label: 'Forecasting' },
  ],
}
type FilterKey = keyof typeof filterOptions
type SortKey = 'time' | 'score' | 'flags'

const verdictTone = { confirmed: 'critical', inconclusive: 'warning' } as const

type SortHeaderProps = { label: string; sortKey: SortKey; sort: SortKey; ascending: boolean; onSort: (key: SortKey) => void }

function SortHeader({ label, sortKey, sort, ascending, onSort }: SortHeaderProps) {
  return (
    <th scope="col" aria-sort={sort === sortKey ? (ascending ? 'ascending' : 'descending') : 'none'}>
      <button type="button" className="flex cursor-pointer items-center gap-1 font-semibold hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" onClick={() => onSort(sortKey)}>
        {label}
        {sort === sortKey ? ascending ? <ArrowUp aria-hidden="true" size={13} strokeWidth={1.5} /> : <ArrowDown aria-hidden="true" size={13} strokeWidth={1.5} /> : null}
      </button>
    </th>
  )
}

function matches(incident: Incident, query: string, filters: Record<FilterKey, string>, userId: string | undefined) {
  const text = query.trim().toLowerCase()
  return (
    (!text || incident.host.toLowerCase().includes(text)) &&
    (filters.status === 'all' || filters.status === 'needs-label' || incident.status === filters.status) &&
    (filters.severity === 'all' || incident.severity === filters.severity) &&
    ownerMatches(filters.owner, incident.acknowledgement?.by, userId) &&
    (filters.source === 'all' || incident.sources.includes(filters.source as Incident['sources'][number]))
  )
}

const sortValue: Record<SortKey, (incident: Incident) => number> = {
  time: (incident) => Date.parse(incident.last_flag_at),
  score: (incident) => incident.peak_score,
  flags: (incident) => incident.flag_count,
}

export function JudgePage() {
  const formatTime = useFormatTime()
  const now = useNow()
  const navigate = useNavigate()
  const userId = useAuthStore((state) => state.user?.id)
  const [params, setParams] = useSearchParams()
  // ponytail: the 200 most recently flagged incidents, filtered here; move the filters to the judge's query if that stops being enough.
  const { data: incidents, error, reload } = usePolledData(useCallback(() => fetchIncidents(), []), POLL_INTERVAL_MS)
  const { data: rcas } = usePolledData(fetchRcas, POLL_INTERVAL_MS)

  // Notifications sent before verdicts had their own page linked to /judge?verdict=<id>.
  const legacy = params.get('verdict')
  if (legacy) return <Navigate to={`/judge/${encodeURIComponent(legacy)}`} replace />

  const query = params.get('q') ?? ''
  const filters = {
    status: params.get('status') ?? 'all',
    severity: params.get('severity') ?? 'all',
    owner: params.get('owner') ?? 'all',
    source: params.get('source') ?? 'all',
  }
  const sortParam = params.get('sort')
  const sort: SortKey = sortParam === 'score' || sortParam === 'flags' ? sortParam : 'time'
  const ascending = params.get('order') === 'asc'

  const set = (key: string, value: string, fallback = 'all') => {
    const next = new URLSearchParams(params)
    if (value && value !== fallback) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  const toggleSort = (key: SortKey) => {
    const next = new URLSearchParams(params)
    next.set('sort', key)
    next.set('order', sort === key && !ascending ? 'asc' : 'desc')
    setParams(next, { replace: true })
  }

  const rcaByAlert = new Map(rcas?.map((rca) => [rca.alert_id, rca]))
  const visible = (incidents ?? [])
    .filter((incident) => matches(incident, query, filters, userId))
    .sort((a, b) => (ascending ? 1 : -1) * (sortValue[sort](a) - sortValue[sort](b)))
  const filtered = Boolean(query) || Object.values(filters).some((value) => value !== 'all')
  const sortProps = { sort, ascending, onSort: toggleSort }
  // A snoozed host is known noise: it stays in the table, but the banner doesn't ask for an owner.
  const unowned = (incidents ?? []).filter((incident) => needsOwner(incident, now))
  const needsLabel = filters.status === 'needs-label'
  const showingUnowned = filters.status === 'open' && filters.severity === 'confirmed' && filters.owner === 'unowned'

  return (
    <div className="space-y-8">
      <PageHeader
        section="Alert adjudication"
        title="Incidents"
        actions={
          <p className="flex items-center gap-2 text-sm text-ink-muted">
            <Gavel aria-hidden="true" size={16} strokeWidth={1.5} />
            Refreshed every {POLL_INTERVAL_MS / 1000} seconds
          </p>
        }
      />
      <p className="max-w-2xl text-ink-muted">
        Every host flagged by detection, prediction or forecasting, grouped so repeat flags of the same problem are
        one incident. Open one for its root cause, flags, metrics and forecast.
      </p>

      {unowned.length > 0 ? (
        <Banner
          tone="critical"
          label="Needs an owner"
          title={`${unowned.length} confirmed incident${unowned.length === 1 ? '' : 's'} open with no owner`}
          action={showingUnowned ? null : (
            <Button variant="secondary" size="sm" onClick={() => setParams({ status: 'open', severity: 'confirmed', owner: 'unowned' }, { replace: true })}>Show only these</Button>
          )}
        >
          Open one and acknowledge it so others know it's being handled.
        </Banner>
      ) : null}

      <section className="grid gap-3 md:grid-cols-[2fr_1fr_1fr_1fr_1fr_auto]" aria-label="Filter incidents">
        <label className="relative block">
          <span className="sr-only">Search host</span>
          <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-muted" size={16} strokeWidth={1.5} />
          <input className="input pl-9" placeholder="Search host…" value={query} onChange={(event) => set('q', event.target.value, '')} />
        </label>
        <Select label="Status" value={filters.status} options={filterOptions.status} onChange={(value) => set('status', value)} />
        <Select label="Severity" value={filters.severity} options={filterOptions.severity} onChange={(value) => set('severity', value)} />
        <Select label="Owner" value={filters.owner} options={filterOptions.owner} onChange={(value) => set('owner', value)} />
        <Select label="Source" value={filters.source} options={filterOptions.source} onChange={(value) => set('source', value)} />
        <Button variant="ghost" disabled={!filtered} onClick={() => setParams({}, { replace: true })}>
          <X aria-hidden="true" size={16} strokeWidth={1.5} />
          Clear
        </Button>
      </section>

      {needsLabel ? <LabelQueue /> : null}

      {error && !needsLabel ? (
        <ErrorState
          message={error}
          hint="The judge service may be starting up or unreachable. Incidents already loaded are still shown below."
          onRetry={() => void reload()}
        />
      ) : null}

      {incidents === null && !error && !needsLabel ? <LoadingState label="Loading incidents…" skeleton="table" slowHint="The judge service is slow to respond." /> : null}

      {incidents !== null && visible.length === 0 && !needsLabel ? (
        <EmptyState
          title={incidents.length === 0 ? 'No incidents yet' : 'No incidents match these filters'}
          description={
            incidents.length === 0
              ? 'Incidents appear here as detection, prediction and forecasting flag hosts.'
              : 'Loosen a filter or clear them to see the rest.'
          }
        />
      ) : null}

      {visible.length > 0 && !needsLabel ? (
        <section>
          <p className="pb-3 text-xs text-ink-muted">
            Showing {visible.length} of {incidents?.length ?? 0} incidents
          </p>
          <div className="overflow-x-auto">
            <table className="data-table">
              <caption className="sr-only">Incidents</caption>
              <thead>
                <tr>
                  <SortHeader label="Last flagged" sortKey="time" {...sortProps} />
                  <th scope="col">Host</th>
                  <th scope="col">Severity</th>
                  <SortHeader label="Flags" sortKey="flags" {...sortProps} />
                  <SortHeader label="Peak score" sortKey="score" {...sortProps} />
                  <th scope="col">Root cause</th>
                  <th scope="col">Owner</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((incident) => {
                  const rca = rcaByAlert.get(incident.lead_verdict_id)
                  const open = incident.status === 'open'
                  return (
                    <tr
                      key={incident.id}
                      className="cursor-pointer"
                      onClick={() => navigate(`/judge/incidents/${incident.id}`)}
                    >
                      <td className="whitespace-nowrap text-ink-muted">{formatTime(incident.last_flag_at)}</td>
                      <td>
                        {/* The link keeps the row reachable by keyboard and screen reader. */}
                        <Link className="font-semibold text-ink hover:underline" to={`/judge/incidents/${incident.id}`} onClick={(event) => event.stopPropagation()}>
                          {incident.host}
                        </Link>
                        {incident.simulated ? <span className="ml-2"><SimulatedBadge simulated /></span> : null}
                        {isSnoozed(incident, now) ? <span className="ml-2"><StatusBadge tone="neutral">Snoozed</StatusBadge></span> : null}
                        <p className="text-xs text-ink-muted">
                          {open ? 'Open' : incident.resolution === 'manual' ? `Resolved by ${incident.resolved_by_name}` : 'Resolved, went quiet'}
                          {' · '}
                          <span className="capitalize">{incident.sources.join(', ')}</span>
                        </p>
                      </td>
                      <td>
                        <StatusBadge tone={open ? verdictTone[incident.severity] : 'neutral'}>
                          {incident.severity === 'confirmed' ? 'Confirmed' : 'Inconclusive'}
                        </StatusBadge>
                      </td>
                      <td>{incident.flag_count}×</td>
                      <td className="font-semibold">{incident.peak_score.toFixed(2)}</td>
                      <td className="text-ink-muted">
                        {rca ? causeLabels[rca.likely_cause] : incident.severity === 'confirmed' ? <span>Investigating…</span> : '—'}
                      </td>
                      <td>
                        {incident.acknowledgement ? (
                          <span className="text-ink">{incident.acknowledgement.by_name}</span>
                        ) : (
                          <StatusBadge tone={open && incident.severity === 'confirmed' ? 'critical' : 'neutral'}>Unowned</StatusBadge>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </div>
  )
}
