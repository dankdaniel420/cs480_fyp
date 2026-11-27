import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import { fetchLatest } from '../../metrics/DataApi'
import { ChartFigure } from '../../reports/charts/ChartFigure'
import { ColumnChart } from '../../reports/charts/ColumnChart'
import { weekColumns } from '../../reports/charts/Scale'
import { Disclosure } from '../../reports/components/Disclosure'
import { ModelScorecard } from '../../reports/components/ModelScorecard'
import { type ModelInputs, rootCauseLine, type ScorecardRow, scorecardRows, type SourceFigures, trend } from '../../reports/Models'
import { clockLabel, rangeLabel, resolvePeriod } from '../../reports/Period'
import { fetchPrediction, fetchResponseReport } from '../../reports/ReportApi'
import { useLoaded } from '../../reports/UseLoaded'
import { fetchRatingSummary } from '../../rca/RcaApi'

const WEEKS: { key: SourceFigures['key']; model: string }[] = [
  { key: 'forecasting', model: 'Forecasting' },
  { key: 'detection', model: 'Detection' },
  { key: 'prediction', model: 'Prediction' },
]

/** The table's links, as seen from Model health: the report's section is a page away, the model's detail is below. */
const here = (row: ScorecardRow): ScorecardRow => ({ ...row, link: row.link.startsWith('#') ? `/report${row.link}` : row.link.startsWith('/models#') ? row.link.slice('/models'.length) : row.link })

/** Eight weeks of one model's confirmed alerts as columns: the labelled-real part lit, the other counts in rows beneath. */
function Weekly({ model, weeks }: { model: string; weeks: NonNullable<ReturnType<typeof trend>> }) {
  const confirmed = weeks.reduce((sum, week) => sum + week.confirmed, 0)
  const real = weeks.reduce((sum, week) => sum + week.real, 0)
  const title = confirmed === 0 ? `${model}: no alerts confirmed in these weeks` : `${model}: ${real} labelled real of ${confirmed} confirmed alerts`
  const columns = weekColumns(weeks, 28, (week) => ({ value: week.confirmed, highlighted: week.real }))
  return (
    <ChartFigure title={title}>
      <ColumnChart
        columns={columns}
        dateLabels
        summary={`${title}, by week.`}
        rows={[
          { header: 'Labelled real', cells: weeks.map((week) => String(week.real)) },
          { header: 'Breach followed', cells: weeks.map((week) => String(week.followed)) },
        ]}
      />
    </ChartFigure>
  )
}

function ScorecardBody({ resolved }: { resolved: ReturnType<typeof resolvePeriod> }) {
  const alertQuery = { from: resolved.alert.from, to: resolved.alert.to, site: null }
  const dataQuery = { from: resolved.data.from, to: resolved.data.to, site: null }
  const response = useLoaded(() => fetchResponseReport(alertQuery), `scorecard-response|${alertQuery.from}|${alertQuery.to}`)
  const prediction = useLoaded(() => fetchPrediction(dataQuery), `scorecard-prediction|${dataQuery.from}|${dataQuery.to}`)
  const rating = useLoaded(fetchRatingSummary, 'scorecard-rating')
  const settled = (loaded: { data: unknown; error: string | null }) => loaded.data !== null || loaded.error !== null

  if (![response, prediction, rating].every(settled)) {
    return <LoadingState label="Loading the scorecard…" skeleton="table" slowHint="The judge service is slow to respond." />
  }
  const report = prediction.data?.report ?? null
  const inputs: ModelInputs = {
    forecasting: report?.totals ?? null,
    flagged: report?.flagged_by ?? null,
    warnedBy: report?.warned_by ?? null,
    alerts: response.data?.by_source ?? null,
    // The scorecard does not use the rule-label scores; they are in the prediction model's detail below.
    prediction: null,
    rootCause: rating.data,
  }
  const rows = scorecardRows(inputs).map(here)
  const nothingLabelled = response.data !== null && response.data.by_source.every((row) => row.labelled === 0)
  const dates = resolved.replay ? [clockLabel(resolved, 'alert'), clockLabel(resolved, 'data')].join(' · ') : rangeLabel(resolved.alert)
  return (
    <div className="space-y-4">
      {response.error ? <ErrorState message={response.error} hint="The alert figures are unavailable; the other lines are not affected." /> : null}
      <ModelScorecard rows={rows} rootCause={rootCauseLine(inputs.rootCause)} id="model-scorecard" clock={`Last 28 days · ${dates}`} />
      {nothingLabelled ? (
        <p className="text-sm text-ink-muted">
          Nothing is labelled yet, so how many alerts were real is not known. Resolved alerts that need a label are listed under{' '}
          <Link className="font-semibold text-ink hover:underline" to="/judge?status=needs-label">Needs a label</Link>.
        </p>
      ) : null}
      {response.data ? (
        <Disclosure summary="Eight weeks, by model">
          <div className="grid gap-8 lg:grid-cols-3">
            {WEEKS.map(({ key, model }) => {
              const weeks = trend(response.data!.weeks, key)
              return weeks ? <Weekly key={key} model={model} weeks={weeks} /> : null
            })}
          </div>
        </Disclosure>
      ) : null}
    </div>
  )
}

/**
 * The models on one table: the Report's scorecard, over the last 28 days, so the two pages cannot disagree.
 * Each read fails on its own: a service that is down changes only its own line.
 */
export function Scorecard() {
  const [now] = useState(() => new Date())
  const latest = useLoaded(fetchLatest, 'scorecard-latest')
  if (latest.data === null && latest.error === null) return <LoadingState label="Loading the scorecard…" skeleton="table" slowHint="The judge service is slow to respond." />
  const newest = latest.data?.reduce<string | null>((max, reading) => (max === null || reading.time > max ? reading.time : max), null) ?? null
  return <ScorecardBody resolved={resolvePeriod({ days: 28, dataTo: null, alertTo: null, site: null }, newest, now)} />
}
