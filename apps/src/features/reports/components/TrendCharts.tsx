import { share } from '../Headline'
import type { PredictionWeek, ResponseWeek } from '../ReportApi'
import { ChartFigure } from '../charts/ChartFigure'
import { ColumnChart } from '../charts/ColumnChart'
import { valuesText, weekColumns } from '../charts/Scale'

const PERIOD_NOTE = "Weeks in semibold are in this report's period."

/** Chart 2, left: breaches per week with the warned-of part highlighted. Data time. Weeks with nothing at all have no bar. */
export function BreachesPerWeek({ weeks, days, clock }: { weeks: PredictionWeek[]; days: number; clock: string | null }) {
  const columns = weekColumns(weeks, days, (w) => (w.breaches + w.no_breach + w.pending === 0 ? null : { value: w.breaches, highlighted: w.predicted }))
  const warned = weeks.map((w, i) => (columns[i].value === null ? '—' : String(w.predicted)))
  const empty = columns.every((column) => column.value === null)
  const summary = `Breaches per week, oldest first: ${valuesText(columns.map((c) => c.value))}; warned of ${warned.join(', ')}.`
  return (
    <ChartFigure title="Breaches per week" clock={clock} footnote={PERIOD_NOTE}>
      <ColumnChart columns={columns} dateLabels labelHeader="Week ending" rows={[{ header: 'Warned of', cells: warned }]} summary={summary} />
      {empty ? <p className="text-ink-muted">No breaches or warnings in these weeks.</p> : null}
    </ChartFigure>
  )
}

/** Chart 2, right: confirmed alerts per week. Alert time. No part is highlighted: false alarms are of the labelled alerts, not of these. */
export function AlertsPerWeek({ weeks, days, clock }: { weeks: ResponseWeek[]; days: number; clock: string | null }) {
  const columns = weekColumns(weeks, days, (w) => (w.confirmed + w.unconfirmed === 0 ? null : { value: w.confirmed }))
  const falseAlarms = weeks.map((w, i) => (columns[i].value === null ? '—' : share(w.labelled_false, w.labelled)))
  const empty = columns.every((column) => column.value === null)
  const summary = `Confirmed alerts per week, oldest first: ${valuesText(columns.map((c) => c.value))}.`
  return (
    <ChartFigure title="Confirmed alerts per week" clock={clock} footnote={PERIOD_NOTE}>
      <ColumnChart columns={columns} dateLabels labelHeader="Week ending" rows={[{ header: 'False alarms of labelled', cells: falseAlarms }]} summary={summary} />
      {empty ? <p className="text-ink-muted">No alerts in these weeks.</p> : null}
    </ChartFigure>
  )
}
