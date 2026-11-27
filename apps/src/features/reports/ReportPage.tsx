import { ToggleGroup } from 'radix-ui'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { formatDate, parseIso } from '../../shared/lib/Calendar'
import { formatTime } from '../../shared/lib/Time'
import { useHashScroll } from '../../shared/lib/UseHashScroll'
import { PageHeader } from '../../shared/ui/PageHeader'
import { Select } from '../../shared/ui/Select'
import { ErrorState, LoadingState } from '../../shared/ui/States'
import { useAuthStore } from '../auth/AuthStore'
import { fetchIncidents } from '../judge/JudgeApi'
import type { Outlook } from '../dashboard/Outlook'
import { fetchHosts, fetchLatest } from '../metrics/DataApi'
import { fetchOutlook } from '../metrics/ForecastApi'
import { fetchLabelCheck, fetchPerformance } from '../models/ModelsApi'
import { fetchRatingSummary } from '../rca/RcaApi'
import { EpisodeRegister } from './components/EpisodeRegister'
import { Glance } from './components/Glance'
import { IncidentRegister } from './components/IncidentRegister'
import { ModelScorecard } from './components/ModelScorecard'
import { NoiseSection } from './components/NoiseSection'
import { PredictionSection } from './components/PredictionSection'
import { ReportActions } from './components/ReportActions'
import { ResponseSection } from './components/ResponseSection'
import { SummaryTiles } from './components/SummaryTiles'
import { TrendTable } from './components/TrendTable'
import { WhereSection } from './components/WhereSection'
import { headline } from './Headline'
import { type ModelInputs, outlookClause, rootCauseLine, scorecardRows } from './Models'
import { clockLabel, type Period, periodFromUrl, periodToUrl, rangeLabel, resolvePeriod, siteOf } from './Period'
import { fetchEpisodes, fetchIncidentRows, fetchPrediction, fetchResponseReport, type Outcome } from './ReportApi'
import { useLoaded } from './UseLoaded'

const ALL_SITES = 'all'
const toggle =
  'h-10 cursor-pointer rounded-sm border border-line px-4 text-sm font-semibold text-ink-muted hover:bg-panel hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring data-[state=on]:border-ink data-[state=on]:bg-panel data-[state=on]:text-ink'

/** Open confirmed alerts as of now, for the whole fleet or the chosen site. */
function RightNow({ site, outlook }: { site: string | null; outlook: Outlook | null }) {
  const open = useLoaded(() => fetchIncidents('open'), 'open')
  if (open.data === null) return null
  const mine = open.data.filter((i) => i.severity === 'confirmed' && !i.simulated && (!site || siteOf(i.host) === site))
  const unowned = mine.filter((i) => !i.acknowledgement).length
  // The risk outlook is data time, but "likely to breach in the next 4 h" is a statement about now.
  const risk = outlookClause((outlook?.rows ?? []).filter((row) => !site || siteOf(row.host) === site), outlook?.horizon_h ?? null)
  return (
    <p className="bg-panel p-4 text-sm" aria-label="Right now">
      <span className="font-semibold">Right now{site ? ` at ${site}` : ''}: </span>
      {mine.length === 0 ? (
        'no confirmed alerts are open'
      ) : (
        <>
          <Link className="font-semibold hover:underline" to="/judge?status=open&severity=confirmed">
            {mine.length} confirmed {mine.length === 1 ? 'alert' : 'alerts'} open
          </Link>
          {unowned > 0 ? (
            <>
              , <Link className="font-semibold hover:underline" to="/judge?status=open&severity=confirmed&owner=unowned">{unowned} with no owner</Link>
            </>
          ) : null}
        </>
      )}
      {risk ? (
        <>
          {' · '}
          <Link className="font-semibold hover:underline" to="/dashboard">{risk}</Link>
        </>
      ) : null}
      .
    </p>
  )
}

export function ReportPage() {
  const [params, setParams] = useSearchParams()
  const [now] = useState(() => new Date())
  const period = periodFromUrl(params)
  const change = (next: Partial<Period>) => setParams(periodToUrl({ ...period, ...next }), { replace: true })

  const latest = useLoaded(fetchLatest, 'latest')
  const newest = latest.data?.reduce<string | null>((max, reading) => (max === null || reading.time > max ? reading.time : max), null) ?? null
  const resolved = resolvePeriod(period, newest, now)
  const query = { from: resolved.alert.from, to: resolved.alert.to, site: period.site }
  const key = `${query.from}|${query.to}|${query.site}`
  const report = useLoaded(() => fetchResponseReport(query), `report|${key}`)
  const register = useLoaded(() => fetchIncidentRows(query), `register|${key}`)
  // Prediction is in data time: its own period, which is the alert one unless the feed is a replay.
  const dataQuery = { from: resolved.data.from, to: resolved.data.to, site: period.site }
  const dataKey = `${dataQuery.from}|${dataQuery.to}|${dataQuery.site}`
  const prediction = useLoaded(() => fetchPrediction(dataQuery), `prediction|${dataKey}`)
  const episodes = useLoaded(() => fetchEpisodes(dataQuery), `episodes|${dataKey}`)
  const [outcome, setOutcome] = useState<Outcome | null>(null)
  const performance = useLoaded(() => fetchPerformance(), 'performance')
  const labelCheck = useLoaded(fetchLabelCheck, 'labelcheck')
  const rating = useLoaded(fetchRatingSummary, 'rating')
  const outlook = useLoaded(fetchOutlook, 'outlook')
  const hosts = useLoaded(fetchHosts, 'hosts')
  const user = useAuthStore((state) => state.user)
  useHashScroll()

  // Test hosts (*.tst.*) are e2e leftovers; the judge leaves them out of the figures too.
  const sites = [...new Set([...(hosts.data ?? []).map((host) => host.site).filter((site) => site !== 'tst'), ...(period.site ? [period.site] : [])])].sort()
  const clock = clockLabel(resolved, 'alert')
  const dataClock = clockLabel(resolved, 'data')
  // null: the judge has no prediction figures (404), so the page leaves those sections and tiles out.
  const predictionReport = prediction.data?.report ?? null
  const predictionSettled = prediction.data !== null || prediction.error !== null
  const episodesSettled = !predictionReport || episodes.data !== null || episodes.error !== null
  const settled = (loaded: { data: unknown; error: string | null }) => loaded.data !== null || loaded.error !== null
  const modelsSettled = [performance, rating, report].every(settled) && predictionSettled
  const modelInputs: ModelInputs = {
    forecasting: predictionReport?.totals ?? null,
    flagged: predictionReport?.flagged_by ?? null,
    warnedBy: predictionReport?.warned_by ?? null,
    alerts: report.data?.by_source ?? null,
    prediction: performance.data,
    labelCheck: labelCheck.data?.available ? labelCheck.data : null,
    rootCause: rating.data,
  }
  const showOutcome = (next: Outcome | null) => {
    setOutcome(next)
    if (next) requestAnimationFrame(() => document.getElementById('report-episodes')?.scrollIntoView())
  }
  const dates = rangeLabel(resolved.alert)
  const meta = resolved.replay
    ? `Readings are a replay that ends ${formatDate(parseIso(resolved.data.last))}, so alerts and responses are dated when people acted: ${dates}.`
    : dates
  const pinned: Period = { days: period.days, dataTo: resolved.data.last, alertTo: resolved.alert.last, site: period.site }

  return (
    <div className="space-y-8">
      <header className="hidden border-b border-ink pb-4 print:block">
        <h1 className="text-[26px] leading-8 font-bold">Sentinel report</h1>
        <p>{period.days} days{period.site ? ` · site ${period.site}` : ''} · {meta}</p>
        <p className="text-xs text-ink-muted">Generated {formatTime(now, 'datetime', 'UTC')}{user ? ` by ${user.name}` : ''}</p>
      </header>

      <div className="print:hidden">
      <PageHeader
        section="Monitoring"
        title="Report"
        description="What Sentinel alerted on, how each model did, how fast people responded and where the alerts came from."
        meta={meta}
        actions={
          <>
            <ToggleGroup.Root
              type="single"
              value={String(period.days)}
              onValueChange={(days) => days && change({ days: days === '28' ? 28 : 7 })}
              aria-label="Period"
              className="flex gap-1"
            >
              <ToggleGroup.Item value="7" className={toggle}>7 days</ToggleGroup.Item>
              <ToggleGroup.Item value="28" className={toggle}>28 days</ToggleGroup.Item>
            </ToggleGroup.Root>
            <div className="w-40">
            <Select
              label="Site"
              value={period.site ?? ALL_SITES}
              options={[{ value: ALL_SITES, label: 'All sites' }, ...sites.map((site) => ({ value: site, label: site }))]}
              onChange={(site) => change({ site: site === ALL_SITES ? null : site })}
            />
            </div>
            <ReportActions report={predictionSettled && episodesSettled && modelsSettled ? report.data : null} rows={register.data} prediction={predictionReport} episodes={episodes.data} models={modelsSettled ? modelInputs : null} pinned={pinned} />
          </>
        }
      />
      </div>

      <RightNow site={period.site} outlook={outlook.data} />

      {report.error ? <ErrorState message={report.error} hint="The judge service may be starting up or unreachable." /> : null}
      {!report.error && (report.data === null || !predictionSettled) ? (
        <LoadingState label="Loading the report…" skeleton="stats" slowHint="The judge service is slow to respond." />
      ) : null}

      {report.data && predictionSettled ? (
        <section aria-label="Summary" className="report-summary space-y-6">
          <p className="max-w-3xl text-base leading-6 text-ink">{headline(report.data.totals, predictionReport?.totals ?? null)}</p>
          <SummaryTiles totals={report.data.totals} previous={report.data.previous} prediction={predictionReport} />
          <Glance
            prediction={predictionReport}
            response={report.data}
            days={period.days}
            dataClock={dataClock}
            alertClock={clock}
            onOutcome={showOutcome}
            weeklyTable={<TrendTable weeks={report.data.weeks} predictionWeeks={predictionReport?.weeks ?? null} dataClock={dataClock} alertClock={clock} />}
          />
        </section>
      ) : null}

      {prediction.error ? <ErrorState message={prediction.error} hint="The prediction figures are unavailable; the alert figures below are not affected." /> : null}
      {predictionReport ? <PredictionSection report={predictionReport} clock={dataClock} /> : null}

      {report.data && predictionSettled ? (
        <>
          {modelsSettled ? <ModelScorecard rows={scorecardRows(modelInputs)} rootCause={rootCauseLine(modelInputs.rootCause)} /> : null}
          <NoiseSection report={report.data} clock={clock} site={period.site} />
          <ResponseSection report={report.data} clock={clock} />
          <WhereSection
            sites={report.data.by_site}
            hosts={report.data.by_host}
            predictionSites={predictionReport?.by_site ?? null}
            predictionHosts={predictionReport?.by_host ?? null}
            dataClock={dataClock}
            alertClock={clock}
            onSite={(site) => change({ site })}
          />
        </>
      ) : null}

      {episodes.error && predictionReport ? <ErrorState message={episodes.error} hint="The episode register could not be loaded." /> : null}
      {predictionReport && episodes.data ? (
        <EpisodeRegister
          rows={episodes.data}
          total={predictionReport.totals.breaches + predictionReport.totals.no_breach + predictionReport.totals.pending}
          clock={dataClock}
          outcome={outcome}
          onOutcome={showOutcome}
        />
      ) : null}

      {report.data ? (
        <>
          {register.error ? <ErrorState message={register.error} hint="The incident register could not be loaded." /> : null}
          {register.data ? <IncidentRegister rows={register.data} total={report.data.totals.confirmed} clock={clock} /> : null}
        </>
      ) : null}

      <footer className="border-t border-rule pt-6 text-xs text-ink-muted">
        <p>Simulated incidents are excluded.</p>
        <p>Figures are computed when the page is opened. Labels added later change earlier periods.</p>
      </footer>
    </div>
  )
}
