import type { ReactNode } from 'react'
import { warnedTitle } from '../Headline'
import type { Outcome, PredictionReport, ResponseReport } from '../ReportApi'
import { forecastWarned } from '../ReportTypes'
import { ChartFigure } from '../charts/ChartFigure'
import { partsText } from '../charts/Scale'
import { SplitBar, type SplitPart } from '../charts/SplitBar'
import { Disclosure } from './Disclosure'
import { AlertsPerWeek, BreachesPerWeek } from './TrendCharts'

function BarRow({ label, total, parts, scaleMax, summary }: { label: string; total: number; parts: SplitPart[]; scaleMax: number; summary: string }) {
  return (
    <div className="space-y-1">
      <p className="text-sm text-ink-muted">
        {label} <span className="font-semibold tabular-nums text-ink">{total}</span>
      </p>
      <SplitBar parts={parts} scaleMax={scaleMax} summary={summary} />
    </div>
  )
}

/** Chart 1: breaches and warnings by outcome, on one scale, the part the title counts in the highlight. */
function DidWeSeeIt({ report, clock, onOutcome }: { report: PredictionReport; clock: string | null; onOutcome: (outcome: Outcome) => void }) {
  const totals = report.totals
  // Forecast warnings: the ones that can end with no breach. Prediction's warnings count in the breaches bar only.
  const forecastBreached = forecastWarned(totals)
  const warnings = forecastBreached + totals.no_breach + totals.pending
  const scaleMax = Math.max(totals.breaches, warnings)
  const pick = (outcome: Outcome) => () => onOutcome(outcome)
  const breachParts: SplitPart[] = [
    { key: 'predicted', label: 'Warned of beforehand', count: totals.predicted, style: 'highlight', onClick: pick('predicted') },
    { key: 'not_predicted', label: 'No warning', count: totals.not_predicted, style: 'bar', onClick: pick('not_predicted') },
  ]
  const warningParts: SplitPart[] = [
    { key: 'predicted', label: 'Breach followed', count: forecastBreached, style: 'highlight', onClick: pick('predicted') },
    { key: 'no_breach', label: 'No breach', count: totals.no_breach, style: 'bar', onClick: pick('no_breach') },
    { key: 'pending', label: 'Still open', count: totals.pending, style: 'hollow', onClick: pick('pending') },
  ]
  const title = warnedTitle(totals)
  const summary = `${title}. Breaches: ${partsText(breachParts)}. Warnings: ${partsText(warningParts)}.`
  return (
    <div className="print:col-span-2">
      <ChartFigure title={title} clock={clock} footnote="A breach is warned of when forecasting (Chronos-2) alerted for it, or prediction flagged its host in the 4 h before it. The warnings bar is forecasting's alerts.">
        <div role="group" aria-label={summary} className="space-y-4">
          <BarRow label="Breaches" total={totals.breaches} parts={breachParts} scaleMax={scaleMax} summary={`Breaches: ${partsText(breachParts)}`} />
          <BarRow label="Warnings" total={warnings} parts={warningParts} scaleMax={scaleMax} summary={`Warnings: ${partsText(warningParts)}`} />
        </div>
        {scaleMax === 0 ? <p className="text-ink-muted">No breaches or warnings in this period.</p> : null}
      </ChartFigure>
    </div>
  )
}

type Props = {
  /** Null when the judge has no prediction figures: the two data-time charts are left out, the alert chart stays. */
  prediction: PredictionReport | null
  response: ResponseReport
  days: 7 | 28
  dataClock: string | null
  alertClock: string | null
  onOutcome: (outcome: Outcome) => void
  /** The weekly figures table, kept behind a closed disclosure under the charts. */
  weeklyTable: ReactNode
}

/** Page one under the tiles: did we see it coming, and the last eight weeks of breaches and alerts. */
export function Glance({ prediction, response, days, dataClock, alertClock, onOutcome, weeklyTable }: Props) {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-[repeat(auto-fit,minmax(18rem,1fr))] gap-8 print:grid-cols-2">
        {prediction ? <DidWeSeeIt report={prediction} clock={dataClock} onOutcome={onOutcome} /> : null}
        {prediction ? <BreachesPerWeek weeks={prediction.weeks} days={days} clock={dataClock} /> : null}
        <AlertsPerWeek weeks={response.weeks} days={days} clock={alertClock} />
      </div>
      <Disclosure id="report-trend" summary="Weekly figures as a table">
        {weeklyTable}
      </Disclosure>
    </div>
  )
}
