import { ApiError, apiGet, apiSend } from '../../shared/lib/Api'
import type { Score } from './BeforeAfter'
import type { Injection, Scenario } from './Injections'
import type { BreachScenario, ScenarioList } from './Scenarios'

const DEMO_API = '/api/demo'

/** The recent injections, or null when demo mode is off (the gateway answers 404). */
export async function fetchInjections(): Promise<Injection[] | null> {
  try {
    return await apiGet<Injection[]>(`${DEMO_API}/injections`, 'Could not load injections')
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 404) return null
    throw cause
  }
}

/** 409 and 422 carry the reason in `detail`; apiSend surfaces it as the error message. */
export function injectIncident(host: string, scenario: Scenario) {
  return apiSend<Injection>('POST', `${DEMO_API}/inject`, { host, scenario }, 'Could not inject the incident')
}

/** Detection's anomaly score per bucket for a host, oldest first. */
export function fetchScores(host: string, since: string, until: string) {
  return apiGet<Score[]>(`${DEMO_API}/scores/${encodeURIComponent(host)}?since=${encodeURIComponent(since)}&until=${encodeURIComponent(until)}`, 'Could not load detection scores')
}

/** Hides every injected reading, alert, incident, RCA and notification; `failed` means some store missed it, so run it again. */
export function resetDemo() {
  return apiSend<{ status: 'done' | 'failed' }>('POST', `${DEMO_API}/reset`, {}, 'Could not reset the demo')
}

/** The breach scenarios, or null when demo mode is off (the gateway answers 404). */
export async function fetchScenarios(): Promise<ScenarioList | null> {
  try {
    return await apiGet<ScenarioList>(`${DEMO_API}/scenarios`, 'Could not load breach scenarios')
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 404) return null
    throw cause
  }
}

/** Fast-forwards the replay to 5 h before the breach; 409 (already past it) carries its reason in `detail`. */
export function startScenario(id: string) {
  return apiSend<BreachScenario>('POST', `${DEMO_API}/scenarios/${encodeURIComponent(id)}/start`, {}, 'Could not start the scenario')
}

/** Pulls the next replay slice through ingestion now. */
export function advanceReplay() {
  return apiSend<{ archived: number; files: string[] }>('POST', `${DEMO_API}/advance`, {}, 'Could not advance the replay')
}
