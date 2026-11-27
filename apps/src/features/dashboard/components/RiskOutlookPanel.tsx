import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { POLL_INTERVAL_MS, usePolledData } from '../../../shared/lib/UsePolledData'
import { Button } from '../../../shared/ui/Button'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import { SimulatedBadge } from '../../judge/components/SimulatedBadge'
import { metricAnchor, metricDefinitions } from '../../metrics/data/MetricDefinitions'
import { fetchLeadTime } from '../../judge/JudgeApi'
import { fetchOutlook } from '../../metrics/ForecastApi'
import { warmingNote } from '../Scenarios'
import { chanceText, leadTimeSentence, type OutlookRow, warnedText, whenText, whySentence } from '../Outlook'

const SHOWN = 5

const chartLink = (row: OutlookRow) => `/metrics?host=${encodeURIComponent(row.host)}#${metricAnchor(row.metric)}`

/** What the forecast says will breach in the next few hours, soonest first. `newestReading` is the data time "in N h" counts from. */
export function RiskOutlookPanel({ newestReading }: { newestReading: string | null }) {
  const formatTime = useFormatTime()
  const outlook = usePolledData(fetchOutlook, POLL_INTERVAL_MS)
  const leadTime = usePolledData(fetchLeadTime, POLL_INTERVAL_MS)
  const [expanded, setExpanded] = useState(false)

  const data = outlook.data
  const horizon = data?.horizon_h ?? 4
  const rows = data?.rows ?? []
  const shown = expanded ? rows : rows.slice(0, SHOWN)
  const forecastFrom = data?.as_of ? `Forecast from ${formatTime(data.as_of)}, data time` : null

  return (
    <section aria-label="Risk outlook">
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-1">
        <div>
          <p className="eyebrow">Risk outlook</p>
          <h2 className="mt-1 text-xl font-semibold text-ink">Likely to breach in the next {horizon} h</h2>
        </div>
        {rows.length > 0 && forecastFrom ? <p className="text-xs text-ink-muted">{forecastFrom}</p> : null}
      </div>

      {warmingNote(data?.history_h) ? <p className="mt-2 text-sm text-ink-muted">{warmingNote(data?.history_h)}</p> : null}

      {data === null ? (
        outlook.error ? (
          <div className="mt-4"><ErrorState message="Risk outlook unavailable." hint="The judge service may be starting up or unreachable." /></div>
        ) : (
          <div className="mt-4"><LoadingState label="Loading the risk outlook…" slowHint="The judge service is slow to respond." /></div>
        )
      ) : data.as_of === null ? (
        <p className="mt-4 text-sm text-ink-muted">No forecast received yet.</p>
      ) : rows.length === 0 ? (
        <p className="mt-4 text-sm text-ink-muted">No host is likely to breach in the next {horizon} h · {forecastFrom}</p>
      ) : (
        <>
          <div className="mt-4 overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Host</th>
                  <th scope="col">Metric</th>
                  <th className="text-right" scope="col">Chance</th>
                  <th scope="col">When (data time)</th>
                  <th scope="col">Why</th>
                  <th scope="col"><span className="sr-only">Chart</span></th>
                </tr>
              </thead>
              <tbody>
                {shown.map((row) => {
                  const definition = metricDefinitions.find((item) => item.key === row.metric)
                  const label = definition?.label ?? row.metric
                  return (
                    <tr key={`${row.host}|${row.metric}`}>
                      <td className="font-semibold">
                        <span className="flex flex-wrap items-center gap-2">
                          <Link className="text-ink hover:underline" to={row.incident_id ? `/judge/incidents/${row.incident_id}` : chartLink(row)}>{row.host}</Link>
                          <SimulatedBadge simulated={row.simulated} />
                        </span>
                      </td>
                      <td>{label}</td>
                      <td className="text-right">{chanceText(row.chance)}</td>
                      <td className="whitespace-nowrap">{whenText(row, newestReading, horizon, (at) => formatTime(at, 'time'))}</td>
                      <td className="text-ink-muted">
                        {whySentence(row, label, definition?.unit ?? '')}
                        {warnedText(row, newestReading) ? <span className="block font-semibold text-ink">{warnedText(row, newestReading)}</span> : null}
                      </td>
                      <td><Link className="whitespace-nowrap text-ink-muted underline hover:text-ink" to={chartLink(row)}>Open chart</Link></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {rows.length > SHOWN ? (
            <Button className="mt-2" size="sm" variant="ghost" onClick={() => setExpanded(!expanded)}>
              {expanded ? 'Show fewer' : `${rows.length - SHOWN} more`}
            </Button>
          ) : null}
        </>
      )}
      {leadTime.data ? <p className="mt-4 text-xs text-ink-muted">{leadTimeSentence(leadTime.data)}</p> : null}
    </section>
  )
}
