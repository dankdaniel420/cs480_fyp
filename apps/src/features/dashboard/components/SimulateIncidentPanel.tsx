import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { usePolledData } from '../../../shared/lib/UsePolledData'
import { Button } from '../../../shared/ui/Button'
import { Select } from '../../../shared/ui/Select'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import { ErrorState } from '../../../shared/ui/States'
import { fetchVerdicts } from '../../judge/JudgeApi'
import { fetchHosts } from '../../metrics/DataApi'
import { fetchInjections, injectIncident, resetDemo } from '../DemoApi'
import { SCENARIOS, type Scenario, stillWaiting, verdictFor } from '../Injections'

const WAITING_POLL_MS = 10_000
// ponytail: idle refresh instead of stopping outright; it also picks up other users' injections.
const IDLE_POLL_MS = 60_000

async function load() {
  const injections = await fetchInjections()
  if (!injections) return { injections: null, verdicts: [] }
  return { injections, verdicts: await fetchVerdicts(200, true) }
}

/** Demo-only: queue a synthetic spike for a host. Renders nothing unless the gateway has demo mode on. */
export function SimulateIncidentPanel() {
  const formatTime = useFormatTime()
  const [waiting, setWaiting] = useState(false)
  // Only the poll speed follows `waiting`: a key would drop the data on each change and `waiting` would flip forever.
  const state = usePolledData(load, waiting ? WAITING_POLL_MS : IDLE_POLL_MS)
  const hosts = usePolledData(fetchHosts, 600_000)
  const [host, setHost] = useState('')
  const [scenario, setScenario] = useState<Scenario>('batch-load')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmingReset, setConfirmingReset] = useState(false)
  const [resetting, setResetting] = useState(false)
  const [resetResult, setResetResult] = useState<string | null>(null)

  const injections = state.data?.injections
  const verdicts = state.data?.verdicts ?? []
  const nowWaiting = injections ? stillWaiting(injections, verdicts) : false
  if (nowWaiting !== waiting) setWaiting(nowWaiting)
  if (!injections) return null

  const hostOptions = (hosts.data ?? []).map((item) => ({ value: item.host, label: item.host }))
  const chosenHost = host || hostOptions[0]?.value || ''

  async function submit() {
    setSubmitting(true)
    setError(null)
    try {
      await injectIncident(chosenHost, scenario)
      await state.reload()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not inject the incident')
    } finally {
      setSubmitting(false)
    }
  }

  async function reset() {
    setConfirmingReset(false)
    setResetting(true)
    setError(null)
    setResetResult(null)
    try {
      const { status } = await resetDemo()
      setResetResult(status === 'done' ? 'Reset done' : 'Reset incomplete — run it again')
      await state.reload()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not reset the demo')
    } finally {
      setResetting(false)
    }
  }

  return (
    <section aria-label="Simulate incident" className="space-y-4 border-t border-rule pt-6">
      <div>
        <p className="eyebrow">Demo mode</p>
        <h2 className="mt-1 text-xl font-semibold text-ink">Simulate incident</h2>
        <p className="mt-1 text-sm text-ink-muted">Raises a host's newest bucket to a synthetic spike, delivered on the next pipeline pull (about a minute) through the real pipeline. Everything it causes is marked Simulated.</p>
      </div>
      <div className="flex flex-wrap items-end gap-4">
        <div className="w-56"><Select label="Host" value={chosenHost} options={hostOptions} onChange={setHost} /></div>
        <div className="w-56"><Select label="Scenario" value={scenario} options={SCENARIOS.map(({ value, label }) => ({ value, label }))} onChange={(value) => setScenario(value as Scenario)} /></div>
        <Button disabled={submitting || !chosenHost} onClick={() => void submit()}>{submitting ? 'Injecting…' : 'Inject'}</Button>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <Button variant="secondary" disabled={resetting || confirmingReset} onClick={() => setConfirmingReset(true)}>{resetting ? 'Resetting…' : 'Reset demo'}</Button>
        {resetResult ? <p className="text-sm font-semibold text-ink" role="status">{resetResult}</p> : null}
      </div>
      {confirmingReset ? (
        <div className="flex flex-wrap items-center gap-4 bg-panel p-4" role="alertdialog" aria-label="Confirm reset">
          <p className="text-sm text-ink">Hides every injected reading, alert, incident, RCA and notification; real data is not touched. It does not stop a running breach scenario or rewind the replay clock.</p>
          <Button size="sm" onClick={() => void reset()}>Confirm</Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirmingReset(false)}>Cancel</Button>
        </div>
      ) : null}
      <p className="text-xs text-ink-muted">{SCENARIOS.find((item) => item.value === scenario)?.description}</p>
      {error ? <ErrorState message={error} /> : null}

      {injections.length > 0 ? (
        <ul className="divide-y divide-rule" aria-label="Recent injections">
          {[...injections].sort((a, b) => b.requested_at.localeCompare(a.requested_at)).map((injection) => {
            const verdict = verdictFor(injection, verdicts)
            return (
              <li className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm" key={injection.id}>
                <span className="font-semibold text-ink">{injection.host} <span className="font-normal text-ink-muted">· {injection.scenario}</span></span>
                <span className="flex flex-wrap items-center gap-4">
                  {injection.status === 'pending' ? <span className="text-xs text-ink-muted">Lands on the next pipeline pull, about a minute</span> : null}
                  {injection.status === 'delivered' && !verdict ? <span className="text-xs text-ink-muted">Delivered, no verdict yet</span> : null}
                  {injection.bucket ? <span className="text-xs text-ink-muted">Bucket {formatTime(injection.bucket)}</span> : null}
                  <StatusBadge tone={injection.status === 'delivered' ? 'positive' : 'neutral'}>{injection.status === 'delivered' ? 'Delivered' : 'Pending'}</StatusBadge>
                  {injection.status === 'delivered' ? <Link className="text-xs font-semibold text-ink hover:underline" to={`/demo/injections/${injection.id}`}>Before / after</Link> : null}
                  {verdict?.incident_id ? <Link className="text-xs font-semibold text-ink hover:underline" to={`/judge/incidents/${verdict.incident_id}`}>Open incident</Link> : null}
                  {verdict ? (
                    <Link className="font-semibold text-ink hover:underline" to={`/judge/${verdict.id}`}>
                      <StatusBadge tone={verdict.verdict === 'confirmed' ? 'critical' : 'warning'}>{verdict.verdict === 'confirmed' ? 'Confirmed' : 'Inconclusive'}</StatusBadge>
                    </Link>
                  ) : null}
                </span>
              </li>
            )
          })}
        </ul>
      ) : null}
    </section>
  )
}
