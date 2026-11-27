import { BarChart4, CheckCircle2 } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { useNow } from '../../shared/lib/UseNow'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { ErrorState, LoadingState } from '../../shared/ui/States'
import { SimulatedBadge } from './components/SimulatedBadge'
import { type StatusTone, StatusBadge } from '../../shared/ui/StatusBadge'
import { useCan } from '../auth/AuthStore'
import { fetchHosts } from '../metrics/DataApi'
import { metricAnchor, metricDefinitions } from '../metrics/data/MetricDefinitions'
import { fetchRcas } from '../rca/RcaApi'
import { RcaPanel } from '../rca/RcaPanel'
import { recentOnHost, whyUnsure } from './Inconclusive'
import { type Episode, type FeedbackLabel, fetchEpisodes, fetchFeedback, fetchIncident, fetchIncidents, fetchPolicy, type IncidentEvent, resolveIncident, submitFeedback } from './JudgeApi'
import { forecastRecord, type RecordRow } from './ForecastRecord'
import { breachedMetrics, flagDetail, lineValue, metricsToCheck } from './IncidentFacts'
import { ActivityPanel } from './components/ActivityPanel'
import { BackLink, Fact, Panel } from './components/DetailLayout'
import { HostMetrics } from './components/HostMetrics'
import { Ownership } from './components/Ownership'
import { ReopenControl } from './components/ReopenControl'
import { SnoozeControl } from './components/SnoozeControl'
import { VerdictFeedback } from './components/VerdictFeedback'
import { isSnoozed } from './Snooze'

const eventLabels: Record<IncidentEvent, { text: string; tone: StatusTone }> = {
  opened: { text: 'Opened', tone: 'info' },
  escalated: { text: 'Escalated', tone: 'warning' },
  repeat: { text: 'Repeat', tone: 'neutral' },
}

/** One incident with everything needed to act on it: what, where, who owns it, why, how it unfolded, and the host's metrics. */
export function IncidentPage() {
  const { id = '' } = useParams()
  const formatTime = useFormatTime()
  const now = useNow()
  const canFeedback = useCan('alerts:feedback')
  const canResolve = useCan('alerts:acknowledge')
  const [resolveError, setResolveError] = useState<string | null>(null)
  const [confirmingResolve, setConfirmingResolve] = useState(false)
  const [resolveNote, setResolveNote] = useState('')
  // A reopen the judge refused; `blockedBy` is the host's newer open incident, so the message can link to it.
  const [reopenFailure, setReopenFailure] = useState<{ message: string; blockedBy: string | null } | null>(null)
  // Resolving doesn't label it by itself: if nobody has said Real incident or False alarm, the confirm offers to as it closes.
  const [unlabelled, setUnlabelled] = useState(false)
  // Bumped when resolving saved a label, so the feedback panel reads it again.
  const [labelled, setLabelled] = useState(0)

  const detail = usePolledData(useCallback(() => fetchIncident(id), [id]), POLL_INTERVAL_MS, id)
  const host = detail.data?.incident.host ?? ''
  // The rest hang off the host, so each waits for the incident and fails on its own.
  const hosts = usePolledData(fetchHosts, POLL_INTERVAL_MS)
  const rcas = usePolledData(fetchRcas, POLL_INTERVAL_MS)
  // The forecast record is about data time, so an incident with none, or a simulated one, has nothing to ask.
  const askEpisodes = detail.data !== null && !detail.data.incident.simulated && !!detail.data.incident.first_observed_at
  const episodes = usePolledData(useCallback(() => (askEpisodes ? fetchEpisodes({ incident_id: id }) : Promise.resolve(null)), [askEpisodes, id]), POLL_INTERVAL_MS, `${id}${askEpisodes}`)
  // Inconclusive incidents get no root cause, so the panel explains why unsure and lists the host's history instead.
  const unsure = detail.data?.incident.severity === 'inconclusive'
  const policy = usePolledData(useCallback(() => (unsure ? fetchPolicy() : Promise.resolve(null)), [unsure]), POLL_INTERVAL_MS, String(unsure))
  const incidents = usePolledData(useCallback(() => (unsure ? fetchIncidents() : Promise.resolve(null)), [unsure]), POLL_INTERVAL_MS, String(unsure))

  if (detail.data === null) {
    return detail.error ? (
      <div className="space-y-4">
        <BackLink />
        <ErrorState message={detail.error} hint="The incident may not exist, or the judge service is unreachable." onRetry={() => void detail.reload()} />
      </div>
    ) : (
      <div className="space-y-8">
        <BackLink />
        <PageHeader section="Alert adjudication" title="Incident" />
        <LoadingState label="Loading the incident…" slowHint="The judge service is slow to respond." />
      </div>
    )
  }

  const { incident, verdicts } = detail.data
  const confirmed = incident.severity === 'confirmed'
  const open = incident.status === 'open'
  const lead = verdicts.find((verdict) => verdict.id === incident.lead_verdict_id) ?? verdicts.at(-1)
  const site = hosts.data?.find((entry) => entry.host === host)
  const rca = rcas.data?.find((entry) => entry.alert_id === incident.lead_verdict_id)
  const history = recentOnHost(incidents.data, incident)

  async function askResolve() {
    // Checked when asked, not on load: someone may have labelled it since. A failed check only skips the reminder.
    const current = lead ? await fetchFeedback(lead.id).catch(() => null) : null
    setUnlabelled(current !== null && current.feedback === null)
    setConfirmingResolve(true)
  }

  /** With a label, the label is saved first: if that fails nothing is resolved, and if the resolve fails the label stays. */
  async function resolve(label?: FeedbackLabel) {
    setConfirmingResolve(false)
    setResolveNote('')
    setResolveError(null)
    if (label && lead) {
      try {
        await submitFeedback(lead.id, label, null)
      } catch (cause) {
        setResolveError(`Not resolved: ${cause instanceof Error ? cause.message : 'could not save the label'}`)
        return
      }
      setLabelled((count) => count + 1)
    }
    try {
      await resolveIncident(incident.id, resolveNote)
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : 'Could not resolve the incident'
      setResolveError(label ? `The label was saved, but the incident is still open: ${message}` : message)
    }
    void detail.reload()
  }

  return (
    <div className="space-y-8">
      <BackLink />

      <PageHeader
        section={open ? 'Open incident' : 'Resolved incident'}
        title={
          <span className="flex flex-wrap items-center gap-3">
            {incident.host}
            <StatusBadge tone={confirmed ? 'critical' : 'warning'}>{confirmed ? 'Confirmed' : 'Inconclusive'}</StatusBadge>
            {!open ? <StatusBadge tone="positive">Resolved</StatusBadge> : null}
            {isSnoozed(incident, now) ? <StatusBadge tone="neutral">Snoozed</StatusBadge> : null}
            <SimulatedBadge simulated={incident.simulated} />
          </span>
        }
        actions={
          <>
            {/* Resolving closes the incident for everyone and can't be undone here, so ask once. */}
            {open && canResolve && !confirmingResolve ? (
              <Button variant="secondary" onClick={() => void askResolve()}>
                <CheckCircle2 aria-hidden="true" size={16} strokeWidth={1.5} />
                Resolve
              </Button>
            ) : null}
            {open && canResolve && confirmingResolve ? (
              <span role="alertdialog" aria-label="Confirm resolve" className="flex flex-wrap items-center gap-2">
                <label className="sr-only" htmlFor="resolve-note">Note (optional)</label>
                <input id="resolve-note" className="input" maxLength={500} placeholder="Note (optional)" value={resolveNote} onChange={(event) => setResolveNote(event.target.value)} />
                {unlabelled ? (
                  <>
                    <span className="text-sm text-ink-muted">{canFeedback ? 'No label yet. Say what it was as you close it.' : 'No label yet.'}</span>
                    {canFeedback ? (
                      <>
                        <Button variant="secondary" onClick={() => void resolve('real_incident')}>Resolve as real incident</Button>
                        <Button variant="secondary" onClick={() => void resolve('false_alarm')}>Resolve as false alarm</Button>
                        <Button variant="ghost" onClick={() => void resolve()}>Resolve without a label</Button>
                      </>
                    ) : (
                      <Button onClick={() => void resolve()}>Resolve without a label</Button>
                    )}
                  </>
                ) : (
                  <>
                    <span className="text-sm text-ink-muted">Close it for everyone?</span>
                    <Button onClick={() => void resolve()}>Resolve</Button>
                  </>
                )}
                <Button variant="ghost" onClick={() => { setConfirmingResolve(false); setResolveNote('') }}>Cancel</Button>
              </span>
            ) : null}
            {!open && canResolve ? (
              <ReopenControl
                incidentId={incident.id}
                onReopened={() => {
                  setReopenFailure(null)
                  void detail.reload()
                }}
                onFailed={(message, blockedBy) => setReopenFailure({ message, blockedBy })}
              />
            ) : null}
            <Button asChild variant="secondary">
              <Link to={`/metrics?host=${encodeURIComponent(incident.host)}`}>
                <BarChart4 aria-hidden="true" size={16} strokeWidth={1.5} />
                Open in Metrics
              </Link>
            </Button>
          </>
        }
      />
      <p className="max-w-3xl text-ink-muted">
            Flagged {incident.flag_count} {incident.flag_count === 1 ? 'time' : 'times'} by{' '}
            {incident.sources.map((source, index) => (
              <span key={source}>
                {index > 0 ? ' and ' : ''}
                <span className="capitalize">{source}</span>
              </span>
            ))}
            ,
            from {formatTime(incident.opened_at)} to {formatTime(incident.last_flag_at)}.
            {!open
              ? incident.resolution === 'manual'
                ? ` Resolved by ${incident.resolved_by_name} at ${formatTime(incident.resolved_at ?? incident.last_flag_at)}.`
                : ` Resolved after going quiet, at ${formatTime(incident.resolved_at ?? incident.last_flag_at)}.`
              : ''}
      </p>
      {resolveError ? <ErrorState message={resolveError} /> : null}
      {reopenFailure ? (
        <ErrorState
          message={reopenFailure.message}
          hint={reopenFailure.blockedBy ? <Link className="font-semibold text-ink underline" to={`/judge/incidents/${reopenFailure.blockedBy}`}>Open the newer incident</Link> : undefined}
        />
      ) : null}

      <div className="grid gap-8 xl:grid-cols-[1fr_1.4fr]">
        <div className="space-y-8">
          <Panel eyebrow="Incident" title="What, where and when">
            <dl className="grid grid-cols-[160px_1fr]">
              <Fact term="Check these metrics">
                <MetricsToCheck episodes={episodes.data ?? []} verdicts={verdicts} formatTime={formatTime} />
              </Fact>
              <Fact term="Flagged by">
                <span className="capitalize">{incident.sources.join(', ')}</span>
              </Fact>
              <Fact term="Peak score">{incident.peak_score.toFixed(2)}</Fact>
              <Fact term="Host">{incident.host}</Fact>
              <Fact term="Site">{site ? site.site : '—'}</Fact>
              <Fact term="First flagged" clock="alert">{formatTime(incident.opened_at)}</Fact>
              <Fact term="Last flagged" clock="alert">{formatTime(incident.last_flag_at)}</Fact>
              <Fact term="Flags">{incident.flag_count}</Fact>
              {askEpisodes ? (
                <Fact term="Breached" clock={episodes.data && breachedMetrics(episodes.data).length > 0 ? 'data' : undefined}>
                  {episodes.data === null ? '—' : <BreachedList episodes={episodes.data} formatTime={formatTime} />}
                </Fact>
              ) : null}
              <Fact term="Newest reading" clock={site ? 'data' : undefined}>{site ? formatTime(site.last_seen) : '—'}</Fact>
            </dl>
          </Panel>

          {lead ? (
            <Panel eyebrow="Ownership" title="Who's on it">
              <Ownership verdictId={lead.id} incidentId={incident.id} acknowledgement={incident.acknowledgement} onChanged={() => void detail.reload()} resolved={!open} />
              <SnoozeControl incidentId={incident.id} snooze={incident.snooze} onChanged={() => void detail.reload()} resolved={!open} />
            </Panel>
          ) : null}

          <ActivityPanel incidentId={incident.id} rcaId={rca?.id ?? null} refreshKey={`${incident.status}|${incident.acknowledgement?.at}|${incident.snooze?.until}|${labelled}`} />
        </div>

        {/* The analysis first, then the verdict on it: read the root cause before saying whether it was real. */}
        <div className="space-y-8">
          <Panel eyebrow="Analysis" title="Root cause" label="Root-cause analysis">
            {confirmed ? (
              <RcaPanel rca={rca} unavailable={rcas.data === null && rcas.error !== null} evidenceOpen />
            ) : (
              <div className="space-y-4 text-sm">
                <p className="text-ink-muted">Only confirmed incidents are investigated for a root cause.</p>
                <div>
                  <p className="eyebrow">Why unsure</p>
                  <p className="mt-1 text-ink">{whyUnsure(incident, policy.data?.policy ?? null)}</p>
                </div>
                {incidents.data ? (
                  <div>
                    <p className="eyebrow">This host's recent incidents</p>
                    {history.length === 0 ? (
                      <p className="mt-1 text-ink-muted">No other recent incidents on this host.</p>
                    ) : (
                      <ul className="mt-1">
                        {history.map((entry) => (
                          <li key={entry.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-rule py-2">
                            <Link className="font-semibold text-ink hover:underline" to={`/judge/incidents/${entry.id}`}>{formatTime(entry.last_flag_at)}</Link>
                            <StatusBadge tone={entry.severity === 'confirmed' ? 'critical' : 'warning'}>{entry.severity === 'confirmed' ? 'Confirmed' : 'Inconclusive'}</StatusBadge>
                            <span className="text-ink-muted">
                              {entry.status === 'open' ? 'Open' : entry.resolution === 'manual' ? `Resolved by ${entry.resolved_by_name}` : 'Resolved, went quiet'}
                              {' · '}
                              <span className="capitalize">{entry.sources.join(', ')}</span>
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                ) : null}
              </div>
            )}
          </Panel>

          {lead ? (
            <Panel eyebrow="Follow-up" title="Was it real?" label="Feedback" id="feedback">
              <VerdictFeedback key={labelled} verdictId={lead.id} canFeedback={canFeedback} host={incident.host} suggestion={detail.data.evidence ?? null} />
            </Panel>
          ) : null}
        </div>
      </div>

      {askEpisodes ? (
        <Panel eyebrow="Data time" title="Predicted?" label="Was it predicted">
          {episodes.data === null ? (
            episodes.error ? <ErrorState message="The forecast record is unavailable." hint="The judge service may be unreachable." /> : <LoadingState label="Loading the forecast record…" slowHint="The judge service is slow to respond." />
          ) : (
            <ForecastRecordTable episodes={episodes.data} />
          )}
        </Panel>
      ) : null}

      <Panel eyebrow="Timeline" title="Flags in this incident" label="Flags">
        <div className="overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">Every flag in this incident, oldest first</caption>
            <thead>
              <tr>
                <th scope="col">Judged</th>
                <th scope="col">Data time</th>
                <th scope="col">Source</th>
                <th scope="col">Score</th>
                <th scope="col">Verdict</th>
                <th scope="col">Effect</th>
              </tr>
            </thead>
            <tbody>
              {verdicts.map((verdict) => {
                const effect = eventLabels[verdict.incident_event ?? 'repeat']
                return (
                  <tr key={verdict.id}>
                    <td className="whitespace-nowrap text-ink-muted">{formatTime(verdict.created_at)}</td>
                    <td className="whitespace-nowrap text-ink-muted">{verdict.observed_at ? formatTime(verdict.observed_at) : '—'}</td>
                    <td className="capitalize" title={verdict.source_id}>
                      {verdict.source_service}
                      {/* What the model saw: the experts that fired, the metrics behind the score, or the metric it forecast over its line. */}
                      {flagDetail(verdict.reason) ? <p className="max-w-md text-xs font-normal normal-case text-ink-muted">{flagDetail(verdict.reason)}</p> : null}
                    </td>
                    <td className="font-semibold">{(verdict.score ?? verdict.confidence).toFixed(2)}</td>
                    <td className="text-ink-muted capitalize">{verdict.verdict}</td>
                    <td>
                      <StatusBadge tone={effect.tone}>{effect.text}</StatusBadge>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-ink-muted">Only flags that open or escalate an incident notify anyone; repeats only count.</p>
      </Panel>

      <HostMetrics
        host={incident.host}
        firstObserved={incident.first_observed_at ?? null}
        lastObserved={incident.last_observed_at ?? null}
        marks={verdicts.flatMap((verdict) => (verdict.observed_at ? [verdict.observed_at] : []))}
        newest={site?.last_seen}
      />
    </div>
  )
}

const metricLabel = (key: string) => metricDefinitions.find((item) => item.key === key)?.label ?? key

/** Per metric: the forecast alerts during this incident and what followed them, plus any breach no alert came before. */
function ForecastRecordTable({ episodes }: { episodes: Episode[] }) {
  const { rows, total } = forecastRecord(episodes)
  if (rows.length === 0) return <p className="text-sm text-ink-muted">No forecast alerts or breaches during this incident.</p>
  const waiting = total.waiting > 0
  const cells = (row: RecordRow) => (
    <>
      <td className="text-right tabular-nums">{row.alerts}</td>
      <td className="text-right tabular-nums">{row.breached}</td>
      <td className="text-right tabular-nums">{row.noBreach}</td>
      {waiting ? <td className="text-right tabular-nums">{row.waiting}</td> : null}
      <td className="text-right tabular-nums">{row.missed}</td>
    </>
  )
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <table className="data-table">
          <caption className="sr-only">Forecast alerts during this incident and what followed them, by metric</caption>
          <thead>
            <tr>
              <th scope="col">Metric</th>
              <th scope="col" className="text-right">Forecast alerts</th>
              <th scope="col" className="text-right">Followed by a breach</th>
              <th scope="col" className="text-right">No breach</th>
              {waiting ? <th scope="col" className="text-right">Still waiting</th> : null}
              <th scope="col" className="text-right">Breaches with no alert</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => <tr key={row.metric}><td className="font-semibold">{metricLabel(row.metric)}</td>{cells(row)}</tr>)}
            {rows.length > 1 ? <tr><td className="font-semibold">{total.metric}</td>{cells(total)}</tr> : null}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-ink-muted">
        A forecast alert is followed by a breach when the metric stays over its line within the alert's 4 h window.
        {waiting ? ' Still waiting: the window has not ended yet.' : ''} Every alert is listed in the{' '}
        <Link className="font-semibold text-ink hover:underline" to="/report#report-episodes">Report's episode register</Link>.
      </p>
    </div>
  )
}

/** The metrics that stayed over their line during the incident: line, first breach and how often. */
function BreachedList({ episodes, formatTime }: { episodes: Episode[]; formatTime: (iso: string) => string }) {
  const breached = breachedMetrics(episodes)
  if (breached.length === 0) return <>No metric stayed over its line</>
  return (
    <ul className="space-y-1">
      {breached.map((b) => {
        const unit = metricDefinitions.find((item) => item.key === b.metric)?.unit
        const line = b.threshold === null ? '' : ` over ${lineValue(b.threshold)}${unit === '%' ? '%' : unit ? ` ${unit}` : ''}`
        return (
          <li key={b.metric}>
            <span className="font-semibold">{metricLabel(b.metric)}</span>
            {line} · {b.count > 1 ? `${b.count} times, first ` : ''}{formatTime(b.first)}
          </li>
        )
      })}
    </ul>
  )
}

/**
 * Where to start diagnosing: the metrics that breached, then the ones the flags name, each a link to its chart below
 * (already on the incident's own window) with why it is listed.
 */
function MetricsToCheck({ episodes, verdicts, formatTime }: { episodes: Episode[]; verdicts: { source_service: string; reason: string }[]; formatTime: (iso: string) => string }) {
  const leads = metricsToCheck(breachedMetrics(episodes), verdicts, metricDefinitions.map((item) => item.key))
  if (leads.length === 0) return <span className="text-ink-muted">None named by the flags; the charts below show every metric</span>
  return (
    <ul className="space-y-1">
      {leads.map((lead) => {
        const why = [lead.breachedAt ? `breached ${formatTime(lead.breachedAt)}` : null, lead.sources.length > 0 ? `named by ${lead.sources.join(', ')}` : null].filter(Boolean).join(' · ')
        return (
          <li key={lead.metric}>
            <a className="font-semibold text-ink underline hover:text-ink-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" href={`#${metricAnchor(lead.metric)}`}>{metricLabel(lead.metric)}</a>
            <span className="text-ink-muted"> · {why}</span>
          </li>
        )
      })}
    </ul>
  )
}
