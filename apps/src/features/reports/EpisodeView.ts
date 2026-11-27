// What the episode chart shows around one episode: the readings' window and the marker texts. Import-free so node --test can load it.

type Episode = {
  outcome: 'pending' | 'predicted' | 'not_predicted' | 'no_breach'
  horizon_h: number
  predicted_at: string | null
  predicted_chance: number | null
  last_flagged_at: string | null
  breach_at: string | null
}

const HOUR = 3_600_000

/**
 * The readings to draw, in data time: from 2 h before the warning (the breach, when there was none) to 1 h after the
 * breach (after the warning's horizon ran out, when there was none).
 */
export function chartWindow(episode: Episode): { since: string; until: string } {
  const first = Date.parse((episode.predicted_at ?? episode.breach_at)!)
  const last = episode.breach_at ? Date.parse(episode.breach_at) : Date.parse(episode.last_flagged_at ?? episode.predicted_at!) + episode.horizon_h * HOUR
  return { since: new Date(first - 2 * HOUR).toISOString(), until: new Date(last + HOUR).toISOString() }
}

/** The text above the chart, in data time, so it prints: "Warned 12:30 · 74%", "Breach 16:00 · no warning". `clock` formats a data time. */
export function markers(episode: Episode, clock: (at: string) => string): string[] {
  const out: string[] = []
  if (episode.predicted_at) out.push(`Warned ${clock(episode.predicted_at)}${episode.predicted_chance === null ? '' : ` · ${Math.round(episode.predicted_chance * 100)}%`}`)
  if (episode.breach_at) out.push(`Breach ${clock(episode.breach_at)}${episode.predicted_at ? '' : ' · no warning'}`)
  else out.push(episode.outcome === 'pending' ? 'No breach yet' : 'No breach followed')
  return out
}
