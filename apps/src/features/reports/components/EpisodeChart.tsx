import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import { fetchHostMetrics } from '../../metrics/DataApi'
import type { MetricForecast } from '../../metrics/ForecastApi'
import { MetricsChart } from '../../metrics/components/MetricsChart'
import { metricDefinitions } from '../../metrics/data/MetricDefinitions'
import { chartWindow, markers } from '../EpisodeView'
import { fetchEpisode } from '../ReportApi'
import type { EpisodeRow } from '../ReportApi'
import { useLoaded } from '../UseLoaded'

/** What the model said against what happened, for one episode: the forecast as it stood at the warning, the readings, the breach line (E2, E3). Loads when opened. */
export function EpisodeChart({ episode }: { episode: EpisodeRow }) {
  const formatTime = useFormatTime()
  const window = chartWindow(episode)
  const loaded = useLoaded(
    () => Promise.all([fetchEpisode(episode.id), fetchHostMetrics(episode.host, window)]),
    `episode|${episode.id}`,
  )
  const definition = metricDefinitions.find((m) => m.key === episode.metric)
  if (loaded.error) return <ErrorState message={loaded.error} hint="The episode or its readings could not be loaded." />
  if (!loaded.data) return <LoadingState label="Loading the chart…" skeleton="lines" slowHint="The judge or data service is slow to respond." />
  const [detail, readings] = loaded.data
  if (!definition) return <p className="text-ink-muted">This metric has no chart.</p>
  const kept = detail.warning_forecast
  // With no forecast to draw, the breach line alone, so the readings still have their line.
  const forecast = (kept ?? { metric: episode.metric, threshold: episode.threshold, breach: null, forecast: [] }) as MetricForecast
  return (
    <div className="space-y-3">
      <p className="flex flex-wrap gap-x-6 text-sm font-semibold">
        {markers(episode, (at) => formatTime(at, 'time')).map((text) => (
          <span key={text}>{text}</span>
        ))}
      </p>
      {episode.predicted_at && !kept ? <p className="text-sm text-ink-muted">The forecast for this warning was not kept.</p> : null}
      <MetricsChart data={readings.points} metric={definition} forecast={forecast} showPastForecast period="the hours around the episode" />
    </div>
  )
}
