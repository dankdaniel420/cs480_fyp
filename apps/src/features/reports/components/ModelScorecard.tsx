import { Link } from 'react-router-dom'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import { share } from '../Headline'
import { type Fraction, SCORECARD_NOTE, type ScorecardRow } from '../Models'
import { Section } from './Section'

const right = 'text-right tabular-nums'
const cell = (fraction: Fraction | null) => (fraction ? share(fraction.part, fraction.whole) : '—')

/**
 * How each alerting model did, on the Report and on Model health: the same columns for every model, so the rows can
 * be compared, and a plain conclusion at the end of each. Root cause raises no alerts, so it is one line beneath.
 */
export function ModelScorecard({ rows, rootCause, title = 'How each model did', id = 'report-models', clock = null }: { rows: ScorecardRow[]; rootCause: string; title?: string; id?: string; clock?: string | null }) {
  return (
    <Section id={id} title={title} clock={clock}>
      <div className="overflow-x-auto">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col" className="text-right">Alerts</th>
              <th scope="col" className="text-right">Real, of labelled</th>
              <th scope="col" className="text-right">False alarms, of labelled</th>
              <th scope="col" className="text-right">Breaches caught</th>
              <th scope="col">Reading</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key}>
                <td>
                  {row.link.startsWith('#') ? (
                    <a className="font-semibold text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" href={row.link}>{row.model}</a>
                  ) : (
                    <Link className="font-semibold text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" to={row.link}>{row.model}</Link>
                  )}
                  <p className="text-xs text-ink-muted">{row.role}</p>
                </td>
                <td className={right}>
                  {row.alerts ?? '—'}
                  {row.alerts !== null && row.labelled !== null && row.alerts > row.labelled ? (
                    <p className="text-xs text-ink-muted">{row.alerts - row.labelled} not labelled</p>
                  ) : null}
                </td>
                <td className={right}>{cell(row.real)}</td>
                <td className={right}>{cell(row.falseAlarms)}</td>
                <td className={right}>
                  {row.caught && row.caught.whole > 0 ? share(row.caught.part, row.caught.whole) : row.caught ? 'No breaches' : '—'}
                  {row.caughtNote && (!row.caught || row.caught.whole > 0) ? <p className="text-xs text-ink-muted">{row.caughtNote}</p> : null}
                </td>
                <td><StatusBadge tone={row.tone}>{row.reading}</StatusBadge></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-sm text-ink">{rootCause}</p>
      <p className="max-w-3xl text-xs text-ink-muted">{SCORECARD_NOTE}</p>
    </Section>
  )
}
