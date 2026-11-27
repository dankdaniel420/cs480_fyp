import { formatNumber } from '../../../shared/lib/Utils'
import { StatBlock } from '../../../shared/ui/StatBlock'
import { type Change, delta, minutesShort, MIN_SAMPLE, share, shareDelta } from '../Headline'
import type { PredictionTotals, ResponseTotals } from '../ReportApi'
import { forecastWarned } from '../ReportTypes'

const line = (change: Change) => (change.verdict ? `${change.text} · ${change.verdict}` : change.text)

type Props = {
  totals: ResponseTotals
  previous: ResponseTotals
  /** Null when the judge has no prediction figures: the three prediction tiles are then left out. */
  prediction: { totals: PredictionTotals; previous: PredictionTotals } | null
}

/** Up to six tiles, each with its change from the previous period in words as well as a sign. */
export function SummaryTiles({ totals, previous, prediction }: Props) {
  // An empty previous period is "nothing to compare", not "zero".
  const before = previous.confirmed + previous.unconfirmed > 0 ? previous : null
  const compare = (change: Change, has = before !== null) => <>{has ? 'vs previous period: ' : null}{line(change)}</>
  const p = prediction?.totals
  const pp = prediction && prediction.previous.breaches + prediction.previous.no_breach + prediction.previous.pending > 0 ? prediction.previous : null
  // Forecast warnings only: prediction's flags never count as a warning with no breach.
  const warned = p ? forecastWarned(p) + p.no_breach : 0
  const warnedBefore = pp ? forecastWarned(pp) + pp.no_breach : 0
  return (
    <section aria-label="Summary figures" className="grid grid-cols-1 gap-8 sm:grid-cols-3 print:gap-4">
      {p ? (
        <>
          <StatBlock
            label="Breaches warned of"
            value={share(p.predicted, p.breaches)}
            detail={compare(shareDelta({ part: p.predicted, whole: p.breaches }, pp && { part: pp.predicted, whole: pp.breaches }, 'up'), pp !== null)}
          />
          <StatBlock
            label="Median warning"
            value={p.median_lead_minutes === null ? '—' : minutesShort(p.median_lead_minutes)}
            detail={
              <>
                {p.predicted > 0 && p.predicted < MIN_SAMPLE ? `from ${p.predicted} warned ${p.predicted === 1 ? 'breach' : 'breaches'} · ` : ''}
                {compare(delta(p.median_lead_minutes, pp && pp.median_lead_minutes, 'minutes', 'up'), pp !== null)}
              </>
            }
          />
          <StatBlock
            label="Forecast warnings with no breach"
            value={share(p.no_breach, warned)}
            detail={compare(shareDelta({ part: p.no_breach, whole: warned }, pp && { part: pp.no_breach, whole: warnedBefore }, 'down'), pp !== null)}
          />
        </>
      ) : null}
      <StatBlock
        label="Confirmed alerts"
        value={formatNumber(totals.confirmed)}
        detail={compare(delta(totals.confirmed, before && before.confirmed, 'count', null))}
      />
      <StatBlock
        label="False alarms"
        value={share(totals.labelled_false, totals.labelled)}
        detail={<>of labelled alerts · {compare(shareDelta({ part: totals.labelled_false, whole: totals.labelled }, before && { part: before.labelled_false, whole: before.labelled }, 'down'))}</>}
      />
      <StatBlock
        label="Median time to acknowledge"
        value={totals.median_ack_minutes === null ? '—' : minutesShort(totals.median_ack_minutes)}
        detail={
          <>
            {totals.acknowledged > 0 && totals.acknowledged < MIN_SAMPLE ? `from ${totals.acknowledged} acknowledged · ` : ''}
            {compare(delta(totals.median_ack_minutes, before && before.median_ack_minutes, 'minutes', 'down'))}
          </>
        }
      />
    </section>
  )
}
