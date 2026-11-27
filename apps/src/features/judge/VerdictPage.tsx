import { BarChart4 } from 'lucide-react'
import { useCallback } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { ErrorState, LoadingState } from '../../shared/ui/States'
import { injectionIdOf } from '../dashboard/BeforeAfter'
import { SimulatedBadge } from './components/SimulatedBadge'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { fetchHosts } from '../metrics/DataApi'
import { fetchRcas } from '../rca/RcaApi'
import { RcaPanel } from '../rca/RcaPanel'
import { useCan } from '../auth/AuthStore'
import { fetchVerdict } from './JudgeApi'
import { BackLink, Fact, Panel } from './components/DetailLayout'
import { HostMetrics } from './components/HostMetrics'
import { Ownership } from './components/Ownership'
import { VerdictFeedback } from './components/VerdictFeedback'

/** One verdict from before incidents, with everything needed to act on it. Newer ones redirect to their incident. */
export function VerdictPage() {
  const { id = '' } = useParams()
  const formatTime = useFormatTime()
  const canFeedback = useCan('alerts:feedback')

  const verdict = usePolledData(useCallback(() => fetchVerdict(id), [id]), POLL_INTERVAL_MS, id)
  const host = verdict.data?.host ?? ''
  // The rest hang off the host, so each waits for the verdict and fails on its own.
  const hosts = usePolledData(fetchHosts, POLL_INTERVAL_MS)
  const rcas = usePolledData(fetchRcas, POLL_INTERVAL_MS)

  if (verdict.data === null) {
    return verdict.error ? (
      <div className="space-y-4">
        <BackLink />
        <ErrorState message={verdict.error} hint="The verdict may not exist, or the judge service is unreachable." onRetry={() => void verdict.reload()} />
      </div>
    ) : (
      <div className="space-y-8">
        <BackLink />
        <PageHeader section="Alert adjudication" title="Verdict" />
        <LoadingState label="Loading the verdict…" slowHint="The judge service is slow to respond." />
      </div>
    )
  }

  const result = verdict.data
  // Verdicts belong to incidents now: show the incident, of which this was one flag.
  if (result.incident_id) return <Navigate to={`/judge/incidents/${result.incident_id}`} replace />
  const confirmed = result.verdict === 'confirmed'
  const site = hosts.data?.find((entry) => entry.host === host)
  const rca = rcas.data?.find((entry) => entry.alert_id === result.id)

  return (
    <div className="space-y-8">
      <BackLink />

      <PageHeader
        section={confirmed ? 'Confirmed alert' : 'Inconclusive alert'}
        title={
          <span className="flex flex-wrap items-center gap-3">
            {result.host}
            <StatusBadge tone={confirmed ? 'critical' : 'warning'}>{confirmed ? 'Confirmed' : 'Inconclusive'}</StatusBadge>
            <SimulatedBadge simulated={result.simulated} />
            {injectionIdOf(result.source_id) ? (
              <Link className="text-sm font-semibold hover:underline" to={`/demo/injections/${injectionIdOf(result.source_id)}`}>Before / after</Link>
            ) : null}
          </span>
        }
        actions={
          <Button asChild variant="secondary">
            <Link to={`/metrics?host=${encodeURIComponent(result.host)}`}>
              <BarChart4 aria-hidden="true" size={16} strokeWidth={1.5} />
              Open in Metrics
            </Link>
          </Button>
        }
      />
      <p className="max-w-3xl text-ink-muted">{result.reason}</p>

      <div className="grid gap-8 xl:grid-cols-[1fr_1.4fr]">
        <div className="space-y-8">
          <Panel eyebrow="Alert" title="What, where and when">
            <dl className="grid grid-cols-[160px_1fr]">
              <Fact term="Flagged by">
                <span className="capitalize">{result.source_service}</span>
              </Fact>
              <Fact term="Score">{(result.score ?? result.confidence).toFixed(2)}</Fact>
              <Fact term="Host">{result.host}</Fact>
              <Fact term="Site">{site ? site.site : '—'}</Fact>
              <Fact term="Judged" clock="alert">{formatTime(result.created_at)}</Fact>
              <Fact term="Newest reading" clock={site ? 'data' : undefined}>{site ? formatTime(site.last_seen) : '—'}</Fact>
              <Fact term="Judge confidence">{Math.round(result.confidence * 100)}%</Fact>
              <Fact term="Policy version">{result.policy_version ?? '—'}</Fact>
              <Fact term="Source reference">
                <span className="font-mono text-xs break-all text-ink-muted">{result.source_id}</span>
              </Fact>
            </dl>
          </Panel>

          <Panel eyebrow="Ownership" title="Who's on it">
            <Ownership verdictId={result.id} acknowledgement={result.acknowledgement} onChanged={() => void verdict.reload()} />
          </Panel>
        </div>

        {/* The analysis first, then the verdict on it: read the root cause before saying whether it was real. */}
        <div className="space-y-8">
          <Panel eyebrow="Analysis" title="Root cause" label="Root-cause analysis">
            {confirmed ? (
              <RcaPanel rca={rca} unavailable={rcas.data === null && rcas.error !== null} evidenceOpen />
            ) : (
              <p className="text-sm text-ink-muted">Only confirmed alerts are investigated for a root cause.</p>
            )}
          </Panel>

          <Panel eyebrow="Follow-up" title="Was it real?" label="Feedback">
            <VerdictFeedback verdictId={result.id} canFeedback={canFeedback} host={result.host} />
          </Panel>
        </div>
      </div>

      <HostMetrics
        host={result.host}
        firstObserved={result.observed_at ?? null}
        lastObserved={result.observed_at ?? null}
        marks={result.observed_at ? [result.observed_at] : []}
        newest={site?.last_seen}
      />
    </div>
  )
}
