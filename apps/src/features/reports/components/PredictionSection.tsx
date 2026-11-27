import { fixedLineSentences, leadTitle, medianCell, MIN_SAMPLE, minutesText, share } from '../Headline'
import { metricLabel } from '../Labels'
import type { PredictionReport } from '../ReportApi'
import { ChartFigure } from '../charts/ChartFigure'
import { ColumnChart } from '../charts/ColumnChart'
import { leadColumns, partsText } from '../charts/Scale'
import { SplitBar } from '../charts/SplitBar'
import { limitsFor } from '../ForecastLimits'
import { Disclosure } from './Disclosure'
import { Bar, Section } from './Section'

const bands: Record<string, string> = { '50-69': '50–69%', '70-89': '70–89%', '90-100': '90–100%' }

/** How much warning each breach got (chart 3); whether a stated chance means anything; by metric (F1-F4). */
export function PredictionSection({ report, clock }: { report: PredictionReport; clock: string | null }) {
  const t = report.totals
  const total = t.breaches + t.no_breach + t.pending
  const columns = leadColumns(report.lead_histogram, t.not_predicted)
  const leadMax = Math.max(0, ...columns.map((c) => c.value ?? 0))
  const metricMax = Math.max(0, ...report.by_metric.map((m) => m.breaches))
  const title = leadTitle(t)
  const median =
    t.median_lead_minutes === null
      ? 'No breach was warned of in this period.'
      : `Median warning ${minutesText(t.median_lead_minutes)}${t.predicted < MIN_SAMPLE ? `, from ${t.predicted} warned ${t.predicted === 1 ? 'breach' : 'breaches'}` : ''}.`
  return (
    <Section id="report-prediction" title="Predicted against actual" clock={clock}>
      {total === 0 ? (
        <p className="text-ink-muted">No breaches or warnings in this period.</p>
      ) : (
        <>
          <div className="max-w-xl print:max-w-none">
            <ChartFigure
              title={title}
              footnote={`${median} A fixed-line monitor gives no warning on any breach.`}
              table={
                <table className="data-table">
                  <caption className="sr-only">Breaches by how long before the breach the warning came</caption>
                  <thead>
                    <tr>
                      <th scope="col">Warning before the breach</th>
                      <th scope="col" className="w-1/2">Breaches</th>
                    </tr>
                  </thead>
                  <tbody>
                    {columns.map((c) => (
                      <tr key={c.key}>
                        <td className="font-semibold">{c.label}</td>
                        <td>
                          {c.value}
                          <Bar value={c.value} max={leadMax} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              }
            >
              <ColumnChart
                columns={columns}
                summary={`${title}. By warning: ${partsText(columns.map((c) => ({ label: c.label, count: c.value ?? 0 })))}.`}
              />
              {t.breaches === 0 ? <p className="text-ink-muted">No breaches in this period.</p> : null}
            </ChartFigure>
          </div>

          <Disclosure summary="Details: when we said…">
          <div className="space-y-2">
            <table className="data-table">
              <caption className="pb-2 text-left text-xs text-ink-muted">
                Warnings grouped by the chance shown when each was first raised. Warnings start at 50%, so lower chances are not shown. Warnings still open are left out.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Chance at first warning</th>
                  <th scope="col" className="text-right">Warnings</th>
                  <th scope="col" className="text-right">Breached</th>
                </tr>
              </thead>
              <tbody>
                {report.calibration.map((c) => (
                  <tr key={c.bin}>
                    <td className="font-semibold">{bands[c.bin]}</td>
                    <td className="text-right">{c.warnings}</td>
                    <td className="text-right">{c.warnings === 0 ? '—' : share(c.breached, c.warnings)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-xs text-ink-muted">Breached means before the warning lapsed, which can be more than 4 h after it was raised.</p>
          </div>
          </Disclosure>

          <div className="space-y-2">
            <h3 className="text-base font-semibold">Against a fixed-line monitor</h3>
            <p className="max-w-3xl text-sm">{fixedLineSentences(report.baseline, t.predicted, t.lead_minutes_total).join(' ')}</p>
            <p className="text-xs text-ink-muted">A host-day is one host on one day, so a replayed day counts once.</p>
          </div>

          {report.by_metric.length > 0 ? (
            <div className="space-y-2">
              <h3 className="text-base font-semibold">By metric</h3>
              <table className="data-table">
                <caption className="sr-only">Breaches by metric</caption>
                <thead>
                  <tr>
                    <th scope="col">Metric</th>
                    <th scope="col" className="text-right">Breaches</th>
                    <th scope="col" className="text-right">Warned of</th>
                    <th scope="col" className="text-right">Missed</th>
                    <th scope="col" className="text-right">Median warning</th>
                    <th scope="col" className="text-right">Warnings with no breach</th>
                  </tr>
                </thead>
                <tbody>
                  {report.by_metric.map((m) => (
                    <tr key={m.key}>
                      <td className="font-semibold">{metricLabel(m.key)}</td>
                      <td className="w-40 text-right">
                        {m.breaches}
                        <SplitBar
                          legend={false}
                          scaleMax={metricMax}
                          summary=""
                          parts={[
                            { key: 'predicted', label: 'Warned of', count: m.predicted, style: 'highlight' },
                            { key: 'not_predicted', label: 'Not warned of', count: m.not_predicted, style: 'bar' },
                          ]}
                        />
                      </td>
                      <td className="text-right">{m.predicted} of {m.breaches}</td>
                      <td className="text-right">{m.not_predicted}</td>
                      <td className="text-right">{medianCell(m.median_lead_minutes, m.predicted)}</td>
                      <td className="text-right">{m.no_breach}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="text-xs text-ink-muted">A median from fewer than 10 warned breaches shows how many it is from in brackets.</p>
              {limitsFor(report.by_metric.map((m) => m.key)).map((sentence) => (
                <p key={sentence} className="max-w-3xl text-sm text-ink-muted">{sentence}</p>
              ))}
            </div>
          ) : null}
        </>
      )}
    </Section>
  )
}
