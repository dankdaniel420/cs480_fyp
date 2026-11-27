import { BarChart3 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { addDays, isoDate, parseIso } from '../../../shared/lib/Calendar'
import { Button } from '../../../shared/ui/Button'
import { DatePicker } from '../../../shared/ui/DatePicker'
import { fetchAlertMetrics, type AlertMetrics } from '../../judge/JudgeApi'

const TODAY = isoDate(new Date())

/**
 * Daily alert volume and labelled false-alarm rate (SCRUM-196). Bars show
 * confirmed alerts per UTC day; the label under each bar shows the
 * false-alarm rate among labelled alerts that day ("–" when none are
 * labelled). Policy-change markers are omitted until SCRUM-174 provides the
 * versioned policy history.
 */
export function AlertVolumeChart() {
  const [host, setHost] = useState('')
  const [range, setRange] = useState({ from: isoDate(addDays(new Date(), -6)), to: TODAY })
  const [data, setData] = useState<AlertMetrics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      // the API's `to` is exclusive, the picker's is inclusive
      setData(await fetchAlertMetrics(host.trim() || undefined, range.from, isoDate(addDays(parseIso(range.to), 1))))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load alert metrics')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const days = data?.days ?? []
  const maxAlerts = Math.max(1, ...days.map((day) => day.alerts))

  return (
    <section aria-label="Alert volume and precision">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="flex items-center gap-2 text-base font-semibold text-ink">
            <BarChart3 aria-hidden="true" size={16} strokeWidth={1.5} />
            Alert volume &amp; precision
          </p>
          <p className="mt-1 text-sm text-ink-muted">
            Confirmed alerts per day. The rate is labelled false alarms ÷ labelled alerts; days without labels show no rate.
          </p>
        </div>

        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            void load()
          }}
        >
          <label className="text-xs text-ink-muted">
            Host
            <input
              value={host}
              onChange={(event) => setHost(event.target.value)}
              placeholder="All hosts"
              className="mt-1 block h-8 w-40 input"
            />
          </label>
          <DatePicker mode="range" label="Period" compact value={range} onChange={setRange} max={TODAY} className="w-60" />
          <Button type="submit" variant="secondary" className="h-8">
            Apply
          </Button>
        </form>
      </div>

      {loading ? <p className="mt-6 text-sm text-ink-muted">Loading alert metrics…</p> : null}
      {error ? (
        <p className="mt-6 text-sm text-critical" role="alert">
          {error}
        </p>
      ) : null}

      {!loading && !error && days.length === 0 ? (
        <p className="mt-6 text-sm text-ink-muted">No confirmed alerts in this range.</p>
      ) : null}

      {!loading && !error && days.length > 0 ? (
        <div className="mt-6" aria-label="Alerts per day">
          <div className="flex h-[140px] items-end gap-2 border-b border-ink">
            {days.map((day) => (
              <div key={day.date} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1 border-t border-rule">
                <span className="text-xs font-semibold tabular-nums text-ink">{day.alerts}</span>
                <div className={`w-full ${day.alerts > 0 && day.alerts === days.find((d) => d.alerts === maxAlerts)?.alerts && day === days.find((d) => d.alerts === maxAlerts) ? 'bg-chart-highlight' : 'bg-chart-bar'}`} style={{ height: `${Math.max(2, (day.alerts / maxAlerts) * 100)}px` }} />
              </div>
            ))}
          </div>
          <div className="mt-1 flex gap-2">
            {days.map((day) => (
              <div key={day.date} className="flex min-w-0 flex-1 flex-col items-center">
                <span className="text-xs text-ink-muted">{day.date.slice(5)}</span>
                <span className="text-xs tabular-nums text-ink-muted">
                  {day.false_alarm_rate === null ? '–' : `${Math.round(day.false_alarm_rate * 100)}%`}
                </span>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </section>
  )
}
