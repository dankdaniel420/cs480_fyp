import { medianCell, share } from '../Headline'
import { addDays, rangeLabel } from '../Period'
import type { PredictionWeek, ResponseWeek } from '../ReportApi'
import { Bar } from './Section'

type Cell = { text: string; value: number | null }
type Column<W> = { title: string; cell: (week: W) => Cell }
type Block = { weeks: { from_date: string; to_date: string }[]; columns: string[]; cells: (Cell | null)[][]; max: number[]; label: string | null }

const alertColumns: Column<ResponseWeek>[] = [
  { title: 'Confirmed alerts', cell: (w) => ({ text: String(w.confirmed), value: w.confirmed }) },
  { title: 'False alarms of labelled', cell: (w) => ({ text: share(w.labelled_false, w.labelled), value: w.labelled_false }) },
  { title: 'Median to acknowledge', cell: (w) => ({ text: medianCell(w.median_ack_minutes, w.acknowledged), value: w.median_ack_minutes }) },
]
const predictionColumns: Column<PredictionWeek>[] = [
  { title: 'Breaches', cell: (w) => ({ text: String(w.breaches), value: w.breaches }) },
  { title: 'Warned of', cell: (w) => ({ text: `${w.predicted} of ${w.breaches}`, value: w.predicted }) },
  { title: 'Median warning', cell: (w) => ({ text: medianCell(w.median_lead_minutes, w.predicted), value: w.median_lead_minutes }) },
]

/** A week with nothing at all shows "—", not 0. Each column's bars are scaled to its own largest value. */
function block<W extends { from_date: string; to_date: string }>(weeks: W[], columns: Column<W>[], empty: (week: W) => boolean, label: string | null): Block {
  const cells = weeks.map((week) => columns.map((column) => (empty(week) ? null : column.cell(week))))
  return {
    weeks,
    columns: columns.map((c) => c.title),
    cells,
    max: columns.map((_, index) => Math.max(0, ...cells.map((row) => row[index]?.value ?? 0))),
    label,
  }
}

const weekLabel = (week: { from_date: string; to_date: string }) => rangeLabel({ from: week.from_date, to: week.to_date, last: addDays(week.to_date, -1) })

type Props = {
  weeks: ResponseWeek[]
  predictionWeeks: PredictionWeek[] | null
  /** Each clock's label in a replay (null on one clock): the heading of its column group. */
  alertClock: string | null
  dataClock: string | null
}

/** The last weeks in 7-day blocks ending with the period (T1), a column group for each clock; the figures behind the weekly charts. */
export function TrendTable({ weeks, predictionWeeks, alertClock, dataClock }: Props) {
  const blocks = [
    ...(predictionWeeks ? [block(predictionWeeks, predictionColumns, (w) => w.breaches + w.no_breach + w.pending === 0, dataClock)] : []),
    block(weeks, alertColumns, (w) => w.confirmed + w.unconfirmed === 0, alertClock),
  ]
  // On one clock the weeks of both groups are the same dates, so one Week column serves; in a replay each group has its own.
  const sameDates = blocks.every((b) => b.weeks.every((w, i) => w.from_date === blocks[0].weeks[i].from_date))
  const rowCount = weeks.length
  return (
      <table className="data-table">
        <caption className="pb-2 text-left text-xs text-ink-muted">
          Seven-day blocks counting back from the end of the period, oldest first. A median from fewer than 10 shows how many it is from in brackets.
        </caption>
        <thead>
          {blocks.length > 1 || blocks[0].label ? (
            <tr>
              {blocks.map((b, index) => (
                <th key={b.columns[0]} scope="colgroup" colSpan={b.columns.length + (sameDates && index > 0 ? 0 : 1)} className="border-b border-rule">
                  {b.label ?? (b.columns[0] === 'Breaches' ? 'Breaches and warnings' : 'Alerts and response')}
                </th>
              ))}
            </tr>
          ) : null}
          <tr>
            {blocks.map((b, index) => [
              ...(sameDates && index > 0 ? [] : [<th key={`${b.columns[0]}-week`} scope="col">Week</th>]),
              ...b.columns.map((title) => (
                <th key={title} scope="col">{title}</th>
              )),
            ])}
          </tr>
        </thead>
        <tbody>
          {Array.from({ length: rowCount }, (_, row) => (
            <tr key={weeks[row].from_date}>
              {blocks.map((b, index) => [
                ...(sameDates && index > 0 ? [] : [<td key={`${b.columns[0]}-week`} className="font-semibold whitespace-nowrap">{weekLabel(b.weeks[row])}</td>]),
                ...b.cells[row].map((cell, column) =>
                  cell === null ? (
                    <td key={b.columns[column]}>—</td>
                  ) : (
                    <td key={b.columns[column]}>
                      {cell.text}
                      <Bar value={cell.value} max={b.max[column]} />
                    </td>
                  ),
                ),
              ])}
            </tr>
          ))}
        </tbody>
      </table>
  )
}
