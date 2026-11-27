import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { ErrorState, LoadingState } from '../../shared/ui/States'
import { causeLabels, fetchRatingSummary, type LikelyCause } from '../rca/RcaApi'
import { sortCorrections } from '../rca/RcaFeedback'
import { MIN_RATED, ratingHeadline, ratingPct } from './TrackRecord'

const label = (cause: string) => causeLabels[cause as LikelyCause] ?? cause
const sourceLabels: Record<string, string> = { template: 'Evidence template', llm: 'Language model' }

function RatingTable({ caption, first, rows }: { caption: string; first: string; rows: { key: string; name: string; rated: number; right: number; accuracy: number | null }[] }) {
  return (
    <div className="overflow-x-auto">
      <h3 className="text-sm font-semibold text-ink">{caption}</h3>
      <table className="data-table mt-2">
        <thead>
          <tr>
            <th scope="col">{first}</th>
            <th scope="col" className="text-right">Rated</th>
            <th scope="col" className="text-right">Right</th>
            <th scope="col" className="text-right">Right %</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <td className="font-semibold text-ink">{row.name}</td>
              <td className="text-right text-ink">{row.rated}</td>
              <td className="text-right text-ink">{row.right}</td>
              <td className="text-right text-ink">{ratingPct(row.rated, row.accuracy)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** How often operators say the RCA named the right cause. A failed fetch only blanks this section. */
export function RcaAccuracy() {
  const summary = usePolledData(fetchRatingSummary, POLL_INTERVAL_MS)
  const data = summary.data
  return (
    <section className="border-t border-rule pt-6" aria-label="Root-cause accuracy">
      <h2 className="text-xl font-semibold text-ink">Root-cause accuracy</h2>
      <p className="mt-1 max-w-3xl text-sm text-ink-muted">
        Each incident gets a suggested cause, from an evidence template or the language model, and operators rate whether it
        was right. Use this to decide how far to trust the suggestion, whether the language model does better than the
        template, and which causes it confuses.
      </p>
      {data === null ? (
        <div className="mt-4">
          {summary.error ? <ErrorState message="Root-cause accuracy unavailable" hint="The judge service may be starting up or unreachable." /> : <LoadingState label="Loading root-cause accuracy…" skeleton="table" slowHint="The judge service is slow to respond." />}
        </div>
      ) : data.rated === 0 ? (
        <p className="mt-2 text-sm text-ink-muted">No ratings yet</p>
      ) : (
        <div className="mt-2 space-y-6">
          <p className="text-base font-semibold text-ink">{ratingHeadline(data.rated, data.total, data.accuracy)}</p>
          {data.rated < MIN_RATED ? <p className="text-sm text-ink-muted">Percentages appear once {MIN_RATED} RCAs are rated; with fewer, one rating swings them too much.</p> : null}
          <div className="grid gap-8 lg:grid-cols-2">
            <RatingTable caption="Template or language model" first="Source" rows={data.by_source.map((r) => ({ ...r, key: r.source, name: sourceLabels[r.source] ?? r.source }))} />
            <RatingTable caption="By cause" first="Cause" rows={data.by_cause.map((r) => ({ ...r, key: r.cause, name: label(r.cause) }))} />
          </div>
          {data.corrections.length > 0 ? (
            <div>
              <h3 className="text-sm font-semibold text-ink">What it got wrong, and what the cause was</h3>
              <ul className="mt-2 space-y-1 text-sm text-ink">
                {sortCorrections(data.corrections).map((c) => (
                  <li key={`${c.said}-${c.was}`}>Said {label(c.said)}, was {label(c.was)} · <span className="tabular-nums">{c.count}</span></li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      )}
    </section>
  )
}
