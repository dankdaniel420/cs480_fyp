import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { usePolledData } from '../../../shared/lib/UsePolledData'
import { Button } from '../../../shared/ui/Button'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import { ErrorState } from '../../../shared/ui/States'
import { fetchEpisodes, fetchVerdicts } from '../../judge/JudgeApi'
import { LeadTimeline } from '../../judge/components/LeadTimeline'
import { fetchLatestForecast } from '../../metrics/ForecastApi'
import { advanceReplay, fetchScenarios, startScenario } from '../DemoApi'
import { alertsFrom, countdown, episodeFrom, metricLabel, scenarioChance, shouldAdvance, warmingUp } from '../Scenarios'

const ACTIVE_POLL_MS = 10_000
const IDLE_POLL_MS = 60_000
// One forecast over every series takes ~25 s on CPU (measured 2026-11-08); faster pulls would outrun it.
const ADVANCE_MS = 30_000
const SHOWN = 5

async function load() {
  const scenarios = await fetchScenarios()
  if (!scenarios?.active) return { scenarios, forecast: null, verdicts: [], episode: null }
  const { host, metric, start_at } = scenarios.active
  const [forecast, verdicts, episodes] = await Promise.all([
    fetchLatestForecast(host),
    fetchVerdicts(200),
    fetchEpisodes({ host, metric, limit: 1 }).catch(() => []),
  ])
  return { scenarios, forecast, verdicts, episode: episodeFrom(episodes[0], start_at) }
}

/** Demo-only: replay a real breach the forecast predicted. Renders nothing unless the gateway has demo mode on. */
export function BreachScenarioPanel() {
  const formatTime = useFormatTime()
  const [active, setActive] = useState(false)
  // Only the poll speed follows `active`. A key would make the hook drop its data on each change, so the scenario
  // vanishes, `active` flips back, the data returns, and the panel re-renders until React gives up (error #301).
  const state = usePolledData(load, active ? ACTIVE_POLL_MS : IDLE_POLL_MS)
  const [paused, setPaused] = useState(false)
  const [starting, setStarting] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const advancing = useRef(false)

  const scenarios = state.data?.scenarios
  const current = scenarios?.active ?? null
  const replayTime = scenarios?.replay_time ?? null
  const running = shouldAdvance(current, replayTime, state.data?.episode?.outcome ?? null)
  if (!!current !== active) setActive(!!current)
  // The replay moved on (a later advance, or the scheduled pull, succeeded): an earlier advance error is stale.
  const [seenReplayTime, setSeenReplayTime] = useState(replayTime)
  if (replayTime !== seenReplayTime) {
    setSeenReplayTime(replayTime)
    setError(null)
  }

  // One advance at a time; the ref guards the interval, the first-after-Start call and a slow response.
  const { reload } = state
  async function advance() {
    if (advancing.current) return
    advancing.current = true
    try {
      await advanceReplay()
      setError(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not advance the replay')
    } finally {
      advancing.current = false
      await reload()
    }
  }
  const latestAdvance = useRef(advance)
  useEffect(() => {
    latestAdvance.current = advance
  })
  useEffect(() => {
    if (!running || paused) return
    const timer = setInterval(() => void latestAdvance.current(), ADVANCE_MS)
    return () => clearInterval(timer)
  }, [running, paused])

  if (!scenarios) return null

  async function start(id: string) {
    setStarting(id)
    setError(null)
    try {
      await startScenario(id)
      setPaused(false)
      await advance()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not start the scenario')
    } finally {
      setStarting(null)
    }
  }

  const forecast = state.data?.forecast
  const alerts = current ? alertsFrom(state.data?.verdicts ?? [], current.host, current.start_at) : []
  const busy = starting !== null
  // The scenario's own metric: a wait or queue warning on the same host must not stand in for it.
  const chance = forecast && current ? scenarioChance(forecast, current.metric) : null
  const predicted = !!forecast && chance !== null && chance >= forecast.flag_score

  return (
    <section aria-label="Predicted breach scenarios" className="space-y-4 border-t border-rule pt-6">
      <div>
        <p className="eyebrow">Demo mode</p>
        <h2 className="mt-1 text-xl font-semibold text-ink">Predicted breach scenarios</h2>
        <p className="mt-1 text-sm text-ink-muted">Real breaches the forecast saw coming. Starting one fast-forwards the real replay to 5 hours before it.</p>
      </div>
      {error ? <ErrorState message={error} /> : null}
      {state.error ? <ErrorState message={state.error} /> : null}

      {current ? (
        <div className="space-y-3 bg-panel p-4" aria-label="Running scenario">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-semibold text-ink"><code className="font-mono">{current.host}</code> · {metricLabel(current.metric)}</p>
            <StatusBadge tone={current.phase === 'breached' ? 'critical' : 'warning'}>{current.phase === 'breached' ? 'Breached' : current.phase === 'run-up' ? 'Run-up' : 'Starting'}</StatusBadge>
          </div>
          <p className="text-sm text-ink-muted">
            Replay time {replayTime ? formatTime(replayTime) : 'unknown'} · <span className="font-semibold text-ink">{countdown(current.onset, replayTime)}</span>
          </p>
          <div className="flex flex-wrap items-center gap-4 text-sm">
            {forecast ? (
              <>
                <span className="text-ink">
                  {chance === null ? 'No breach chance reported' : `${Math.round(chance * 100)}% breach chance within ${forecast.horizon_h} h`}
                </span>
                <StatusBadge tone={predicted ? 'critical' : 'neutral'}>{predicted ? 'Breach predicted' : 'No breach predicted'}</StatusBadge>
                {warmingUp(forecast.history_h) ? <span className="text-ink-muted">{warmingUp(forecast.history_h)}</span> : null}
              </>
            ) : <span className="text-ink-muted">No forecast yet</span>}
          </div>
          <LeadTimeline episode={state.data?.episode ?? null} alerts={alerts} newestReading={replayTime} live={running} />
          <Link className="inline-block text-sm font-semibold text-ink hover:underline" to={`/metrics?host=${encodeURIComponent(current.host)}`}>Open metrics</Link>
          <div className="flex flex-wrap items-center gap-4">
            {running ? (
              <>
                <p className="text-xs text-ink-muted">Advancing every 30 s{paused ? ' (paused)' : ''}</p>
                <Button size="sm" variant="secondary" onClick={() => setPaused(!paused)}>{paused ? 'Resume' : 'Pause'}</Button>
              </>
            ) : <p className="text-xs font-semibold text-ink">Scenario complete</p>}
          </div>
        </div>
      ) : (
        <p className="text-sm text-ink-muted">Replay time {replayTime ? formatTime(replayTime) : 'unknown'}</p>
      )}

      {scenarios.upcoming.length > 0 ? (
        <ul className="divide-y divide-rule" aria-label="Upcoming scenarios">
          {scenarios.upcoming.slice(0, SHOWN).map((item) => (
            <li className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm" key={item.id}>
              <span className="font-semibold text-ink"><code className="font-mono">{item.host}</code> <span className="font-normal text-ink-muted">· {metricLabel(item.metric)}</span></span>
              <span className="flex flex-wrap items-center gap-4">
                <span className="text-xs text-ink-muted">Breach {formatTime(item.onset)} · forecast alerted {item.lead_h} h ahead in a backtest with 28 days of history</span>
                <Button size="sm" disabled={busy} onClick={() => void start(item.id)}>{starting === item.id ? 'Starting…' : 'Start'}</Button>
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-ink-muted">No upcoming scenarios.</p>}
    </section>
  )
}
