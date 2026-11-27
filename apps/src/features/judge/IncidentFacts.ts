// What an incident page says about the metrics behind it. Import-free so node --test can load it.

type BreachEpisode = { metric: string; threshold: number | null; breach_at: string | null }

/** One metric that stayed over its line during the incident: its line, its first breach, and how many breaches. */
export type Breached = { metric: string; threshold: number | null; first: string; count: number }

/** The metrics that breached, earliest first; a metric that breached more than once is one entry with its count. */
export function breachedMetrics(episodes: BreachEpisode[]): Breached[] {
  const byMetric = new Map<string, Breached>()
  for (const { metric, threshold, breach_at } of episodes) {
    if (!breach_at) continue
    const seen = byMetric.get(metric)
    if (!seen) byMetric.set(metric, { metric, threshold, first: breach_at, count: 1 })
    else {
      seen.count += 1
      if (Date.parse(breach_at) < Date.parse(seen.first)) seen.first = breach_at
    }
  }
  return [...byMetric.values()].sort((a, b) => Date.parse(a.first) - Date.parse(b.first))
}

/**
 * What the model saw, from a verdict's reason. The judge writes "<source> scored <s>, <at or below the line>." and then
 * the model's own detail ("Experts that fired: cpu, swap."); the first sentence repeats the score and verdict columns.
 */
export function flagDetail(reason: string): string {
  const cut = reason.indexOf('. ')
  return cut === -1 ? '' : reason.slice(cut + 2).trim()
}

/** A line value as people read it: whole from 100 up, otherwise up to two decimals without trailing zeros. */
export function lineValue(value: number): string {
  if (Math.abs(value) >= 100) return Math.round(value).toString()
  return value.toFixed(2).replace(/\.?0+$/, '')
}

/** Prediction's experts, as the metrics each one watches. */
const EXPERT_METRICS: Record<string, string[]> = { cpu: ['Avg_CPU'], load: ['LoadAvg'], iowait: ['Avg Wait', 'Avg Queue'], swap: ['pgSwapOutGB'] }

/** A metric worth opening first, and why: when it breached, and which models named it. */
export type MetricLead = { metric: string; breachedAt: string | null; sources: string[] }

/**
 * The metrics to look at first for an incident: the ones that breached (earliest first), then the ones its flags
 * name (prediction's experts, the metric forecasting saw over its line, the metrics behind detection's score), the
 * most-named first. `keys` are the metric keys the page can chart.
 */
export function metricsToCheck(breached: Breached[], flags: { source_service: string; reason: string }[], keys: string[], limit = 4): MetricLead[] {
  const leads = new Map<string, MetricLead>()
  const lead = (metric: string) => {
    const found = leads.get(metric) ?? { metric, breachedAt: null, sources: [] }
    leads.set(metric, found)
    return found
  }
  for (const b of breached) lead(b.metric).breachedAt = b.first
  for (const { source_service: source, reason } of flags) {
    const detail = flagDetail(reason)
    const experts = /Experts that fired: ([a-z, ]+)/.exec(detail)?.[1]
    const named = experts
      ? experts.split(',').flatMap((expert) => EXPERT_METRICS[expert.trim()] ?? [])
      : keys.filter((key) => detail.includes(key))
    for (const metric of named) {
      const found = lead(metric)
      if (!found.sources.includes(source)) found.sources.push(source)
    }
  }
  const order = [...leads.keys()]
  return [...leads.values()]
    .sort((a, b) =>
      (a.breachedAt === null ? 1 : 0) - (b.breachedAt === null ? 1 : 0)
      || (a.breachedAt && b.breachedAt ? Date.parse(a.breachedAt) - Date.parse(b.breachedAt) : 0)
      || b.sources.length - a.sources.length
      || order.indexOf(a.metric) - order.indexOf(b.metric))
    .slice(0, limit)
}
