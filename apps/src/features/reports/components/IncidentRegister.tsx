import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { duration } from '../../dashboard/Outlook'
import type { IncidentRow } from '../ReportApi'
import { Section } from './Section'

export const REGISTER_ROWS = 20

const labels = { real_incident: 'Real incident', false_alarm: 'False alarm' }
const closing = (row: IncidentRow) => (row.status === 'open' ? 'Open' : row.resolution === 'manual' ? 'By a person' : 'Went quiet')

/** The period's confirmed incidents, newest first: the rows behind the totals (H4). `total` is the report's count. */
export function IncidentRegister({ rows, total, clock }: { rows: IncidentRow[]; total: number; clock: string | null }) {
  const formatTime = useFormatTime()
  const shown = rows.slice(0, REGISTER_ROWS)
  return (
    <Section id="report-register" title="Incident register" clock={clock}>
      {rows.length === 0 ? (
        <p className="text-ink-muted">No confirmed incidents in this period.</p>
      ) : (
        <>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Host</th>
                <th scope="col">Confirmed</th>
                <th scope="col">Readings flagged from (data time)</th>
                <th scope="col">Owner</th>
                <th scope="col">Acknowledged after</th>
                <th scope="col">Label</th>
                <th scope="col">Closed</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.id}>
                  <td className="font-semibold">
                    <Link className="hover:underline" to={`/judge/incidents/${encodeURIComponent(row.id)}`}>{row.host}</Link>
                  </td>
                  <td>{formatTime(row.confirmed_at)}</td>
                  <td>{row.observed_at ? formatTime(row.observed_at) : '—'}</td>
                  <td>{row.owner ?? '—'}</td>
                  <td>{row.ack_minutes === null ? 'Not acknowledged' : duration(row.ack_minutes)}</td>
                  <td>{row.label ? labels[row.label] : 'Not labelled'}</td>
                  <td>{closing(row)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-xs text-ink-muted">
            {rows.length > shown.length
              ? `Showing the newest ${shown.length} of ${total}. ${rows.length - shown.length} more are in the CSV${total > rows.length ? `, which holds the newest ${rows.length}` : ''}.`
              : `All ${total} shown.`}
          </p>
        </>
      )}
    </Section>
  )
}
