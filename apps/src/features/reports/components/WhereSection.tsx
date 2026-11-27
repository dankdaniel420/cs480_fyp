import { medianCell } from '../Headline'
import type { PredictionGroup, ResponseGroup } from '../ReportApi'
import { SplitBar } from '../charts/SplitBar'
import { type WhereRow, whereRows } from '../Where'
import { Disclosure } from './Disclosure'
import { Section } from './Section'

const right = 'text-right'

function Table({ title, rows, label, withPrediction, dataClock, alertClock, onSite }: { title: string; rows: WhereRow[]; label: string; withPrediction: boolean; dataClock: string | null; alertClock: string | null; onSite?: (site: string) => void }) {
  const breachMax = Math.max(0, ...rows.map((row) => row.prediction?.breaches ?? 0))
  return (
    <table className="data-table">
      <caption className="sr-only">{title}</caption>
      <thead>
        {withPrediction || alertClock ? (
          <tr>
            <th scope="col" />
            {withPrediction ? <th scope="colgroup" colSpan={4} className="border-b border-rule">{dataClock ?? 'Breaches and warnings'}</th> : null}
            <th scope="colgroup" colSpan={3} className="border-b border-rule">{alertClock ?? 'Alerts and response'}</th>
          </tr>
        ) : null}
        <tr>
          <th scope="col">{label}</th>
          {withPrediction ? (
            <>
              <th scope="col" className={right}>Breaches</th>
              <th scope="col" className={right}>Warned of</th>
              <th scope="col" className={right}>Missed</th>
              <th scope="col" className={right}>Warnings with no breach</th>
            </>
          ) : null}
          <th scope="col" className={right}>Confirmed alerts</th>
          <th scope="col" className={right}>With no owner</th>
          <th scope="col" className={right}>Median to acknowledge</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ key, prediction: p, response: r }) => (
          <tr key={key}>
            <td className="font-semibold">
              {onSite ? (
                <button type="button" className="cursor-pointer font-semibold hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" onClick={() => onSite(key)}>
                  {key}
                </button>
              ) : (
                key
              )}
            </td>
            {withPrediction ? (
              <>
                <td className={`${right} w-32`}>
                  {p?.breaches ?? 0}
                  {p && p.breaches > 0 ? (
                    <SplitBar
                      legend={false}
                      scaleMax={breachMax}
                      summary=""
                      parts={[
                        { key: 'predicted', label: 'Warned of', count: p.predicted, style: 'highlight' },
                        { key: 'not_predicted', label: 'Not warned of', count: p.not_predicted, style: 'bar' },
                      ]}
                    />
                  ) : null}
                </td>
                <td className={right}>{p && p.breaches > 0 ? `${p.predicted} of ${p.breaches}` : '—'}</td>
                <td className={right}>{p?.not_predicted ?? 0}</td>
                <td className={right}>{p?.no_breach ?? 0}</td>
              </>
            ) : null}
            <td className={right}>{r?.confirmed ?? 0}</td>
            <td className={right}>{r ? r.closed_unowned + r.open_unowned : 0}</td>
            <td className={right}>{r ? medianCell(r.median_ack_minutes, r.acknowledged) : '—'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

type Props = {
  sites: ResponseGroup[]
  hosts: ResponseGroup[]
  /** Null when the judge has no prediction figures. */
  predictionSites: PredictionGroup[] | null
  predictionHosts: PredictionGroup[] | null
  /** Each clock's label in a replay (null on one clock): the heading of its column group. */
  dataClock: string | null
  alertClock: string | null
  onSite: (site: string) => void
}

/**
 * Which sites and hosts the breaches and the alerts came from, and how they were handled (W1): workload, not noise,
 * which has its own section with the noisiest hosts. A site name filters the whole report.
 */
export function WhereSection({ sites, hosts, predictionSites, predictionHosts, dataClock, alertClock, onSite }: Props) {
  const siteRows = whereRows(predictionSites, sites)
  const withPrediction = predictionSites !== null
  return (
    <Section id="report-where" title="Where" clock={null}>
      {siteRows.length === 0 ? (
        <p className="text-ink-muted">No breaches or confirmed alerts in this period.</p>
      ) : (
        <>
          <Table title="By site" rows={siteRows} label="Site" withPrediction={withPrediction} dataClock={dataClock} alertClock={alertClock} onSite={onSite} />
          <Disclosure summary="Details: the ten hosts with the most breaches and alerts">
            <Table title="The ten hosts with the most breaches and alerts" rows={whereRows(predictionHosts, hosts).slice(0, 10)} label="Host" withPrediction={withPrediction} dataClock={dataClock} alertClock={alertClock} />
          </Disclosure>
          <p className="text-xs text-ink-muted">A median from fewer than 10 shows how many it is from in brackets.</p>
        </>
      )}
    </Section>
  )
}
