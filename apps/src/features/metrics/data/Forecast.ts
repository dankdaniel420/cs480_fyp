// Forecasting takes ~25 s a batch, so its newest forecast trails the newest
// reading by a bucket in normal running, and by hours for a minute after a
// catch-up (a stack restart, a demo fast-forward). Further apart than this,
// the forecast was made from readings the charts have moved past.
// ponytail: four 15-minute buckets; widen if forecasting runs slower than the feed.
const MAX_LAG_MS = 60 * 60_000

/** The host's forecast when it starts from about its latest reading (`latest`, an ISO time); otherwise none. */
export function currentForecast<F extends { host: string; origin: string }>(forecast: F | null, host: string, latest: string | undefined) {
  if (forecast?.host !== host || latest === undefined) return undefined
  return Math.abs(Date.parse(latest) - Date.parse(forecast.origin)) <= MAX_LAG_MS ? forecast : undefined
}

/**
 * Why the chart draws no forecast, in words, or null when it draws one. The
 * usual case is a forecast made before the readings jumped ahead (a replay
 * restart, a fast-forward): say so with both times rather than a bare "yet".
 */
export function noForecastReason<F extends { host: string; origin: string }>(
  forecast: F | null,
  host: string,
  latest: string | undefined,
  format: (iso: string) => string,
): string | null {
  if (forecast?.host !== host) return 'No forecast for this host yet. Forecasts run each pull.'
  if (latest === undefined) return 'No recent readings to forecast from.'
  if (currentForecast(forecast, host, latest)) return null
  const starts = `The latest forecast starts at ${format(forecast.origin)}`
  return Date.parse(forecast.origin) < Date.parse(latest)
    ? `${starts}, before the newest reading (${format(latest)}). Forecasts run each pull and should catch up.`
    : `${starts}, after the newest reading (${format(latest)}).`
}
