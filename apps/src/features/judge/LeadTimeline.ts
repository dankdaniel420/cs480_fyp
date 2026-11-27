// Pure builder for the "Predicted?" timeline: forecast alert, breach, detection alert, in data time.
// No imports, so node's test runner loads it directly.

export type TimelineEpisode = {
  outcome: 'pending' | 'predicted' | 'not_predicted' | 'no_breach'
  horizon_h: number
  predicted_at: string | null
  breach_at: string | null
  lead_minutes: number | null
  forecast_verdict_id: string | null
}

/** A flag of the incident (or of the host since a scenario started), with the data time of the bucket it flagged. */
export type TimelineAlert = { id: string; source_service: string; observed_at?: string | null }

export type Step = {
  key: 'forecast' | 'breach' | 'alert'
  label: string
  /** Data time; null when the step did not happen. */
  at: string | null
  /** The verdict this step is, when it is one. */
  verdictId: string | null
  /** One sentence of why, for a step that did not happen. */
  detail: string | null
}

export type Chip = { text: string; tone: 'positive' | 'warning' | 'neutral' }

export type Timeline = { steps: Step[]; chip: Chip }

/** "3 h 30 min", "45 min", "2 h". */
function span(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return [h > 0 ? `${h} h` : '', m > 0 || h === 0 ? `${m} min` : ''].filter(Boolean).join(' ')
}

const minutesBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / 60_000)

const NO_DETECTION = 'Detection flags what is unusual for this host, and this level is one it reaches regularly.'

/** The first detection alert by data time; failing that, the first prediction alert. */
function alertStep(alerts: TimelineAlert[]): Step {
  const dated = alerts
    .filter((alert) => alert.observed_at && (alert.source_service === 'detection' || alert.source_service === 'prediction'))
    .sort((a, b) => Date.parse(a.observed_at ?? '') - Date.parse(b.observed_at ?? ''))
  const found = dated.find((alert) => alert.source_service === 'detection') ?? dated[0]
  if (!found) return { key: 'alert', label: 'No detection alert', at: null, verdictId: null, detail: NO_DETECTION }
  const name = found.source_service === 'detection' ? 'Detection alert' : 'Prediction alert'
  return { key: 'alert', label: name, at: found.observed_at ?? null, verdictId: found.id, detail: null }
}

const forecastStep = (episode: TimelineEpisode): Step => ({
  key: 'forecast',
  label: 'Forecast alert',
  at: episode.predicted_at,
  verdictId: episode.forecast_verdict_id,
  detail: null,
})

const breachStep = (at: string): Step => ({ key: 'breach', label: 'Breach', at, verdictId: null, detail: null })

/**
 * The steps and the chip for one episode, or for none (`episode` null: nothing was forecast).
 * `newestReading` is the data time "ago" counts to. `live`: a scenario still running, where no episode
 * yet means "not yet", not "never".
 */
export function buildTimeline(
  episode: TimelineEpisode | null,
  alerts: TimelineAlert[],
  newestReading: string | null,
  live = false,
): Timeline {
  if (episode === null) {
    if (live) {
      const waiting = { key: 'forecast', label: 'No forecast alert yet', at: null, verdictId: null, detail: null } as const
      return { steps: [waiting], chip: { text: 'No forecast alert yet', tone: 'neutral' } }
    }
    const none = { key: 'forecast', label: 'No forecast alert', at: null, verdictId: null, detail: 'There was no forecast alert before this alert.' } as const
    return { steps: [none, alertStep(alerts)], chip: { text: 'Not predicted', tone: 'warning' } }
  }

  if (episode.outcome === 'predicted' && episode.breach_at) {
    const chip: Chip = { text: `Caught ${span(episode.lead_minutes ?? 0)} early`, tone: 'positive' }
    return { steps: [forecastStep(episode), breachStep(episode.breach_at), alertStep(alerts)], chip }
  }
  if (episode.outcome === 'not_predicted' && episode.breach_at) {
    const missing: Step = { key: 'forecast', label: 'No forecast alert', at: null, verdictId: null, detail: null }
    const warned = episode.predicted_at ? { ...missing, label: 'No forecast alert before the breach' } : missing
    return { steps: [warned, breachStep(episode.breach_at), alertStep(alerts)], chip: { text: 'Not predicted', tone: 'warning' } }
  }
  if (episode.outcome === 'no_breach') {
    const noBreach: Step = { key: 'breach', label: `No breach within ${episode.horizon_h} h`, at: null, verdictId: null, detail: null }
    return { steps: [forecastStep(episode), noBreach], chip: { text: 'Forecast alert, no breach', tone: 'neutral' } }
  }
  // pending
  const waiting: Step = { key: 'breach', label: 'No breach yet', at: null, verdictId: null, detail: null }
  const ago = episode.predicted_at && newestReading ? minutesBetween(episode.predicted_at, newestReading) : 0
  const chip: Chip = ago > 0 ? { text: `Warned ${span(ago)} ago`, tone: 'warning' } : { text: 'Forecast alert, no breach yet', tone: 'warning' }
  return { steps: [forecastStep(episode), waiting], chip }
}
