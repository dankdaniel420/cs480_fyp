import { useState } from 'react'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { Button } from '../../../shared/ui/Button'
import { minutesText } from '../Headline'
import { metricLabel, outcomeLabels } from '../Labels'
import type { EpisodeRow, Outcome } from '../ReportApi'
import { EpisodeChart } from './EpisodeChart'
import { Section } from './Section'

/** How many rows the printed page keeps; the rest are in the CSV. */
export const PRINT_ROWS = 20
const SCREEN_ROWS = 20

/**
 * The period's episodes, newest first: the rows behind the outcome bar (E1). Times are data time. `total` is the
 * prediction report's count, which the register holds in full unless it is over the 500-row cap.
 */
export function EpisodeRegister({ rows, total, clock, outcome, onOutcome }: { rows: EpisodeRow[]; total: number; clock: string | null; outcome: Outcome | null; onOutcome: (outcome: Outcome | null) => void }) {
  const formatTime = useFormatTime()
  const [all, setAll] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const chosen = outcome ? rows.filter((row) => row.outcome === outcome) : rows
  const shown = all ? chosen : chosen.slice(0, SCREEN_ROWS)
  return (
    <Section id="report-episodes" title="Episode register" clock={clock}>
      {rows.length === 0 ? (
        <p className="text-ink-muted">No breaches or warnings in this period.</p>
      ) : (
        <>
          {outcome ? (
            <p className="flex items-center gap-3 text-sm print:hidden">
              <span>Showing only: <span className="font-semibold">{outcomeLabels[outcome]}</span> ({chosen.length})</span>
              <Button variant="ghost" size="sm" onClick={() => onOutcome(null)}>Show all</Button>
            </p>
          ) : null}
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Host</th>
                <th scope="col">Metric</th>
                <th scope="col">Warned at</th>
                <th scope="col" className="text-right">Chance at first warning</th>
                <th scope="col">Breached at</th>
                <th scope="col" className="text-right">Warning time</th>
                <th scope="col">Outcome</th>
                <th scope="col" className="print:hidden"><span className="sr-only">Chart</span></th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row, index) => {
                const hidden = index >= PRINT_ROWS ? 'print:hidden' : undefined
                return [
                  <tr key={row.id} className={hidden}>
                    <td className="font-semibold">{row.host}</td>
                    <td>{metricLabel(row.metric)}</td>
                    <td>{row.predicted_at ? formatTime(row.predicted_at) : '—'}</td>
                    <td className="text-right">{row.predicted_chance === null ? '—' : `${Math.round(row.predicted_chance * 100)}%`}</td>
                    <td>{row.breach_at ? formatTime(row.breach_at) : '—'}</td>
                    <td className="text-right">{row.lead_minutes === null ? '—' : minutesText(row.lead_minutes)}</td>
                    <td>{outcomeLabels[row.outcome]}</td>
                    <td className="print:hidden">
                      <Button variant="ghost" size="sm" aria-expanded={open === row.id} onClick={() => setOpen(open === row.id ? null : row.id)}>
                        {open === row.id ? 'Hide chart' : 'Show chart'}
                      </Button>
                    </td>
                  </tr>,
                  open === row.id ? (
                    <tr key={`${row.id}-chart`} className={hidden}>
                      <td colSpan={8}>
                        <EpisodeChart episode={row} />
                      </td>
                    </tr>
                  ) : null,
                ]
              })}
            </tbody>
          </table>
          {chosen.length === 0 ? <p className="text-ink-muted">No episode has this outcome in the period.</p> : null}
          <p className="text-xs text-ink-muted">
            {total > rows.length ? `The register holds the newest ${rows.length} of ${total} episodes. ` : ''}
            {chosen.length > shown.length ? `Showing ${shown.length} of ${chosen.length}.` : `Showing all ${chosen.length}.`}
            {chosen.length > PRINT_ROWS ? <span className="hidden print:inline"> The printed report keeps the first {PRINT_ROWS}; {chosen.length - PRINT_ROWS} more are in the CSV.</span> : null}
          </p>
          {chosen.length > SCREEN_ROWS ? (
            <Button variant="secondary" size="sm" className="print:hidden" onClick={() => setAll(!all)}>
              {all ? `Show the newest ${SCREEN_ROWS}` : `Show all ${chosen.length}`}
            </Button>
          ) : null}
        </>
      )}
    </Section>
  )
}
