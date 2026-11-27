import { Link } from 'react-router-dom'
import { POLL_INTERVAL_MS, usePolledData } from '../../../shared/lib/UsePolledData'
import { useCan } from '../../auth/AuthStore'
import { HostLines } from '../../judge/components/HostLines'
import { fetchPolicy, fetchPolicySuggestions } from '../../judge/JudgeApi'
import { judgedTitle, share } from '../Headline'
import { noisiestHosts } from '../Noise'
import { siteOf } from '../Period'
import type { ResponseReport } from '../ReportApi'
import { ChartFigure } from '../charts/ChartFigure'
import { partsText } from '../charts/Scale'
import { SplitBar, type SplitPart } from '../charts/SplitBar'
import { Section } from './Section'

/**
 * How noisy the alerts were (N1-N3), where the false alarms came from, and the host lines the labels suggest: the
 * evidence and the fix in one place. Which model was noisy is on the scorecard above.
 */
export function NoiseSection({ report, clock, site }: { report: ResponseReport; clock: string | null; site: string | null }) {
  const { totals } = report
  const canWrite = useCan('thresholds:write')
  const policy = usePolledData(fetchPolicy, POLL_INTERVAL_MS)
  const suggestions = usePolledData(fetchPolicySuggestions, POLL_INTERVAL_MS)
  const unlabelled = totals.confirmed - totals.labelled
  const parts: SplitPart[] = [
    { key: 'false', label: 'False alarm', count: totals.labelled_false, style: 'highlight' },
    { key: 'real', label: 'Real', count: totals.labelled_real, style: 'bar' },
    { key: 'unjudged', label: 'Nobody judged', count: unlabelled, style: 'hollow' },
  ]
  const title = judgedTitle(totals)
  const noisy = noisiestHosts(report.by_host)
  // The suggestions cover every host; a report for one site shows only that site's.
  const suggested = (suggestions.data?.suggestions ?? []).filter((s) => !site || siteOf(s.host) === site)
  const reload = () => {
    void policy.reload()
    void suggestions.reload()
  }

  return (
    <Section id="report-noise" title="Alert noise" clock={clock}>
      <div className="max-w-xl print:max-w-none">
        <ChartFigure title={title}>
          <SplitBar parts={parts} summary={`${title}. Confirmed alerts: ${partsText(parts)}.`} />
        </ChartFigure>
      </div>

      <dl className="grid grid-cols-[minmax(0,260px)_1fr] text-sm">
        <dt className="border-b border-rule py-2 text-ink-muted">Confirmed alerts</dt>
        <dd className="border-b border-rule py-2 tabular-nums">
          {totals.confirmed} · {share(totals.labelled, totals.confirmed)} labelled
        </dd>
        <dt className="border-b border-rule py-2 text-ink-muted">False alarms, of those labelled</dt>
        <dd className="border-b border-rule py-2 font-semibold tabular-nums">{share(totals.labelled_false, totals.labelled)}</dd>
        <dt className="border-b border-rule py-2 text-ink-muted">Not labelled yet</dt>
        <dd className="border-b border-rule py-2 tabular-nums">
          {unlabelled === 0 ? (
            'None'
          ) : (
            <Link className="font-semibold hover:underline" to="/judge?severity=confirmed">
              {unlabelled} of {totals.confirmed} confirmed alerts have no label
            </Link>
          )}
        </dd>
      </dl>

      <section aria-label="Noisiest hosts" className="space-y-2">
        <h3 className="text-base font-semibold text-ink">Noisiest hosts</h3>
        <p className="max-w-2xl text-sm text-ink-muted">
          False alarms spread across many hosts point at a model; false alarms piled on a few hosts point at those hosts, such
          as a nightly job or a broken metric, which a stricter host line or a fix to the host deals with.
        </p>
        {noisy.length === 0 ? (
          <p className="text-sm text-ink-muted">No host had an alert labelled a false alarm in this period.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Host</th>
                  <th scope="col" className="text-right">False alarms</th>
                  <th scope="col" className="text-right">Of labelled</th>
                  <th scope="col" className="text-right">Confirmed alerts</th>
                </tr>
              </thead>
              <tbody>
                {noisy.map((host) => (
                  <tr key={host.key}>
                    <td className="font-semibold">
                      <Link className="text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" to={`/judge?q=${encodeURIComponent(host.key)}`}>{host.key}</Link>
                    </td>
                    <td className="text-right tabular-nums">{host.labelled_false}</td>
                    <td className="text-right tabular-nums">{share(host.labelled_false, host.labelled)}</td>
                    <td className="text-right tabular-nums">{host.confirmed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* An older judge without the routes, or a failed read: the suggestions are simply left out, with the way to the page. */}
      {policy.data && suggestions.data ? (
        <div className="print:hidden">
          <HostLines current={policy.data} suggestions={suggested} canWrite={canWrite} onSaved={reload} only="suggestions" />
        </div>
      ) : policy.error || suggestions.error ? (
        <p className="text-sm text-ink-muted print:hidden">
          Suggested host lines are unavailable. <Link className="font-semibold text-ink hover:underline" to="/thresholds">Open the thresholds page</Link>
        </p>
      ) : null}
    </Section>
  )
}
