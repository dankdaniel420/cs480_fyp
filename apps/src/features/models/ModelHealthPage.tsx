import { Activity, ArrowUpCircle, ChevronDown, ChevronRight, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CHAR_PX, chartHeight } from '../../shared/lib/ChartSize'
import { useMeasuredWidth } from '../../shared/lib/UseMeasuredWidth'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { useHashScroll } from '../../shared/lib/UseHashScroll'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { cn, formatNumber } from '../../shared/lib/Utils'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { Select } from '../../shared/ui/Select'
import { Banner } from '../../shared/ui/Banner'
import { StatBlock } from '../../shared/ui/StatBlock'
import { EmptyState, ErrorState, LoadingState } from '../../shared/ui/States'
import { StatusBadge, type StatusTone } from '../../shared/ui/StatusBadge'
import { useCan } from '../auth/AuthStore'
import { fetchLabelSummary } from '../judge/JudgeApi'
import { LABELS_CHECK_NOT_TRAIN, holdoutLabelLine, labelCounterLine } from './LabelLines'
import { labelCheckLine } from '../reports/Models'
import { EXPERTS, fetchLabelCheck, fetchModels, fetchPerformance, type Metrics, type ModelVersion, type Performance, promoteModel, startRetrain, type Summary, WINDOWS, type Window } from './ModelsApi'
import { verdictText, type Verdict } from './PromoteVerdict'
import { retrainFailureText } from './RetrainFailure'
import { formatRate, ratePath } from './Trend'
import { trackRecordSummary } from './TrackRecord'
import { RcaAccuracy } from './RcaAccuracy'
import { Changes } from './components/Changes'
import { ModelImpact } from './components/ModelImpact'
import { Scorecard } from './components/Scorecard'

const windowLabels: Record<Window, string> = { '24h': 'Last 24 hours', '7d': 'Last 7 days', '30d': 'Last 30 days' }
const expertLabels: Record<(typeof EXPERTS)[number], string> = { cpu: 'CPU', iowait: 'I/O wait', load: 'Load per core', swap: 'Swap' }

function Tile({ label, value, hint, tone }: { label: string; value: string; hint: string; tone?: 'warning' }) {
  return (
    <StatBlock label={label} value={value} detail={hint} tone={tone} />
  )
}

function WindowSummary({ summary, targets }: { summary: Summary; targets: Performance['targets'] }) {
  const highFpr = summary.fpr !== null && summary.fpr > targets.max_fpr
  const lowRecall = summary.recall !== null && summary.recall < targets.min_recall
  return (
    <div className="space-y-8">
      <div className="grid grid-cols-2 gap-8 lg:grid-cols-4">
        <Tile label="Precision" value={formatRate(summary.precision)} hint={`${summary.tp} right of ${summary.tp + summary.fp} flagged`} />
        <Tile label="Recall" value={formatRate(summary.recall)} hint={`${summary.tp} caught of ${summary.tp + summary.fn} critical`} tone={lowRecall ? 'warning' : undefined} />
        <Tile label="F1" value={summary.f1 === null ? '—' : summary.f1.toFixed(2)} hint="Balance of the two" />
        <Tile label="False-positive rate" value={formatRate(summary.fpr, 2)} hint={`${summary.fp} of ${summary.fp + summary.tn} normal buckets · target ≤ ${formatRate(targets.max_fpr, 0)}`} tone={highFpr ? 'warning' : undefined} />
      </div>
      <div className="overflow-x-auto">
        <table className="data-table">
          <caption className="sr-only">Each expert against its own rule</caption>
          <thead>
            <tr>
              <th>Expert</th>
              <th className="text-right">Precision</th>
              <th className="text-right">Recall</th>
              <th className="text-right">FPR</th>
              <th className="text-right">TP / FP / FN</th>
            </tr>
          </thead>
          <tbody>
            {EXPERTS.map((expert) => {
              const m = summary.experts[expert]
              return (
                <tr key={expert}>
                  <td className="font-semibold text-ink">{expertLabels[expert]}</td>
                  <td className="text-right text-ink">{formatRate(m.precision)}</td>
                  {/* An expert off target is coloured and bold, so the one dragging the model down is the one you see. */}
                  <td className={cn('text-right', m.recall !== null && m.recall < targets.min_recall ? 'font-semibold text-warning' : 'text-ink')}>{formatRate(m.recall)}</td>
                  <td className={cn('text-right', m.fpr !== null && m.fpr > targets.max_fpr ? 'font-semibold text-warning' : 'text-ink')}>{formatRate(m.fpr, 2)}</td>
                  <td className="text-right text-ink-muted">{m.tp} / {m.fp} / {m.fn}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

const series = [
  { key: 'f1', label: 'F1', className: 'text-chart-line', dash: undefined },
  { key: 'recall', label: 'Recall', className: 'text-ink-muted', dash: '4 3' },
  { key: 'fpr', label: 'False-positive rate', className: 'text-ink-muted', dash: '1 3' },
] as const

/** Daily F1, recall and false-positive rate over the last 30 days of data, with the FPR target as a dashed line. */
function DailyTrend({ daily, targets }: { daily: NonNullable<Performance['daily']>; targets: Performance['targets'] }) {
  // Drawn in real pixels at the container's width, so the 12 px text is 12 px; the height grows with the width.
  const [box, width] = useMeasuredWidth()
  const height = chartHeight(width, 0.22, 200, 300)
  const pad = { left: 36, top: 8, bottom: 22 }
  const plotWidth = width - pad.left - 8
  const plotHeight = height - pad.top - pad.bottom
  const fprY = pad.top + (1 - targets.max_fpr) * plotHeight
  return (
    <section className="border-t border-rule pt-6" aria-label="Daily trend">
      <h2 className="text-xl font-semibold text-ink">Daily trend</h2>
      <p className="mt-1 text-sm text-ink-muted">Each data day of the last 30. A missing point is a day where the rate is undefined.</p>
      <div ref={box} className="mt-4 w-full min-w-0">
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="block h-auto max-w-full" role="img" aria-label={`F1, recall and false-positive rate for ${daily.length} days`}>
        {[0, 0.5, 1].map((tick) => {
          const y = pad.top + (1 - tick) * plotHeight
          return <g key={tick}><line x1={pad.left} x2={pad.left + plotWidth} y1={y} y2={y} className={tick === 0 ? 'stroke-ink' : 'stroke-rule'} /><text x={pad.left - 6} y={y + 4} textAnchor="end" className="fill-ink-muted text-xs">{tick * 100}%</text></g>
        })}
        <line x1={pad.left} x2={pad.left + plotWidth} y1={fprY} y2={fprY} className="stroke-warning" strokeWidth="1.5" strokeDasharray="1 3" strokeLinecap="round" />
        <text x={pad.left + plotWidth} y={fprY - 5} textAnchor="end" className="fill-warning stroke-canvas text-xs" style={{ paintOrder: 'stroke', strokeWidth: 3, strokeLinejoin: 'round' }}>FPR target {formatRate(targets.max_fpr, 0)}</text>
        <g transform={`translate(${pad.left} ${pad.top})`}>
          {series.map((s) => (
            <path key={s.key} d={ratePath(daily.map((day) => day[s.key]), plotWidth, plotHeight)} fill="none" className={s.className} stroke="currentColor" strokeWidth="1.5" strokeDasharray={s.dash} vectorEffect="non-scaling-stroke" />
          ))}
        </g>
        {daily.length ? <>
          <text x={pad.left} y={height - 6} className="fill-ink-muted text-xs">{daily[0].date}</text>
          {/* The end date is dropped rather than overlap the first when the chart is too narrow for both. */}
          {daily.length > 1 && plotWidth >= 2 * 10 * CHAR_PX + 16 ? <text x={pad.left + plotWidth} y={height - 6} textAnchor="end" className="fill-ink-muted text-xs">{daily[daily.length - 1].date}</text> : null}
        </> : null}
      </svg>
      </div>
      <ul className="mt-3 flex flex-wrap gap-4 text-xs text-ink-muted">
        {series.map((s) => <li key={s.key} className="flex items-center gap-2"><span className={cn('h-0.5 w-4', s.dash ? cn('border-t-2 border-current', s.dash === '1 3' ? 'border-dotted' : 'border-dashed') : 'bg-current', s.className)} />{s.label}</li>)}
      </ul>
    </section>
  )
}

function HoldoutLine({ m }: { m: Metrics }) {
  return <>F1 {m.f1 === null ? '—' : m.f1.toFixed(2)} · precision {formatRate(m.precision, 0)} · recall {formatRate(m.recall, 0)} · false-positive rate {formatRate(m.fpr, 2)}</>
}

function HoldoutCell({ m }: { m?: Metrics }) {
  if (!m) return <span className="text-ink-muted">—</span>
  return <span><span className="block whitespace-nowrap">F1 {m.f1 === null ? '—' : m.f1.toFixed(2)} · precision {formatRate(m.precision, 0)}</span><span className="block whitespace-nowrap">recall {formatRate(m.recall, 0)} · false-positive rate {formatRate(m.fpr, 2)}</span></span>
}

const verdictTone: Record<Verdict, StatusTone> = { better: 'positive', worse: 'critical', mixed: 'warning' }

const statusTone: Record<ModelVersion['status'], StatusTone> = {
  training: 'info',
  candidate: 'warning',
  current: 'positive',
  retired: 'neutral',
  failed: 'critical',
}

export function ModelHealthPage() {
  const canRetrain = useCan('models:retrain')
  const when = useFormatTime()
  const [span, setSpan] = useState<Window>('7d')
  const [notice, setNotice] = useState<{ tone: 'error' | 'positive'; text: string } | null>(null)
  const [pending, setPending] = useState(false)
  // The server refuses a candidate it calls worse without a reason; the reason typed here is sent, stored and audited.
  const [confirming, setConfirming] = useState<string | null>(null)
  const [promoteReason, setPromoteReason] = useState('')
  const [confirmingRetrain, setConfirmingRetrain] = useState(false)
  // Promoted versions whose before/after is open.
  const [opened, setOpened] = useState<string[]>([])
  const openVersion = (name: string) => setOpened((now) => (now.includes(name) ? now : [...now, name]))
  // '' is whichever version prediction serves; picking another shows its history.
  const [version, setVersion] = useState('')
  const performance = usePolledData(() => fetchPerformance(version || undefined), POLL_INTERVAL_MS, version)
  const models = usePolledData(fetchModels, POLL_INTERVAL_MS)
  const perf = performance.data
  // The serving model against the incidents operators labelled: the fairer test than the rules (spec S6).
  const labelCheck = usePolledData(fetchLabelCheck, POLL_INTERVAL_MS)
  const labelLine = labelCheck.data?.available ? labelCheckLine(labelCheck.data) : null
  useHashScroll()
  const versions = models.data?.versions ?? []
  const training = versions.some((v) => v.status === 'training')
  // The counter: labels changed since the serving model was trained. The image's bundle has no training time.
  const serving = versions.find((v) => v.status === 'current')
  const trainedAt = serving?.created_at ?? null
  const counter = usePolledData(async () => ({ since: trainedAt ?? '', counts: await fetchLabelSummary(undefined, trainedAt ?? undefined) }), POLL_INTERVAL_MS, trainedAt ?? '')
  const counterLine = models.data && counter.data?.since === (trainedAt ?? '') ? labelCounterLine(counter.data.counts, models.data.current, trainedAt) : null

  async function act(action: () => Promise<unknown>, done: string) {
    setPending(true)
    setNotice(null)
    try {
      await action()
      setNotice({ tone: 'positive', text: done })
    } catch (cause) {
      setNotice({ tone: 'error', text: cause instanceof Error ? cause.message : 'Something went wrong' })
    } finally {
      setPending(false)
      void models.reload()
      void performance.reload()
    }
  }

  return (
    <div className="min-w-0 space-y-8">
      <PageHeader
        section="Models"
        title="Model health"
        description={
          <p>
            How each model is doing, then the prediction model in detail: how it is scored, its versions, and how often the
            suggested root causes are right. The Report shows the same scorecard for any period.
          </p>
        }
        actions={
          <>
          {perf ? <span className="flex items-center gap-2 text-sm font-semibold text-ink"><Activity aria-hidden="true" size={16} strokeWidth={1.5} />{perf.model_version}</span> : null}
          {versions.length > 1 ? (
            <Select
              label="Model version"
              className="w-64"
              value={version || 'current'}
              options={[{ value: 'current', label: 'Serving now' }, ...versions.map((v) => ({ value: v.version, label: `${v.version} (${v.status})` }))]}
              onChange={(picked) => setVersion(picked === 'current' ? '' : picked)}
            />
          ) : null}
          </>
        }
      />

      <Scorecard />

      <Changes versions={versions} onOpenVersion={openVersion} />

      <h2 id="prediction-detail" className="scroll-mt-24 border-t border-rule pt-6 text-xl font-semibold text-ink">Prediction model in detail</h2>
      <div className="max-w-3xl space-y-2 text-sm text-ink-muted">
        <p>
          The prediction model flags hosts entering a critical state. Every 15-minute bucket it scores, flagged or not, is checked
          against the critical-state rules on the same clean data: CPU over 90%, I/O wait over 30%, load over 2 per core, or swap
          rising. Windows end at the newest data bucket{perf?.as_of ? ` (${when(perf.as_of)})` : ''}.{' '}
          <Link className="font-semibold text-ink hover:underline" to="/judge?source=prediction">Incidents this model raised</Link>
        </p>
        <p>
          So these figures say how closely the model matches the rules. A flag the rules do not call critical counts as a false
          positive, even when it was an early sign of a real problem, which is why the check against incidents operators
          labelled is the fairer test of whether it helps.
        </p>
      </div>
      {labelLine ? <p className="text-sm font-semibold text-ink">Against incidents operators labelled: {labelLine}</p> : null}

      {performance.error ? <ErrorState message={performance.error} hint="The monitoring service may be starting up or unreachable." onRetry={() => void performance.reload()} /> : null}
      {perf === null && !performance.error ? <LoadingState label="Loading model performance…" skeleton="stats" slowHint="The monitoring service is slow to respond." /> : null}

      {perf?.retrain.recommended ? (
        <Banner tone="warning" label="Retrain recommended" title="Retraining is recommended">
          <ul className="list-disc pl-5 text-sm">{perf.retrain.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
        </Banner>
      ) : null}

      {notice?.tone === 'error' ? <ErrorState message={notice.text} /> : null}
      {notice?.tone === 'positive' ? <p className="bg-positive-surface p-4 text-sm font-semibold text-positive" role="status">{notice.text}</p> : null}

      {perf && !perf.windows ? <EmptyState title="No data yet" description="Scores appear once the clean archive and the prediction log have their first batches." /> : null}

      {perf?.windows ? (
        <section className="space-y-4" aria-label="Performance by window">
          <div className="inline-flex gap-2" role="group" aria-label="Time window">
            {WINDOWS.map((w) => (
              <button key={w} type="button" aria-pressed={span === w} onClick={() => setSpan(w)} className={cn('h-8 cursor-pointer rounded-sm border px-3 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring', span === w ? 'border-ink bg-panel text-ink' : 'border-line text-ink-muted hover:bg-panel hover:text-ink')}>
                {windowLabels[w]}
              </button>
            ))}
          </div>
          <p className="text-base font-semibold text-ink">{trackRecordSummary(perf.windows[span], perf.targets.max_fpr)}</p>
          <p className="text-sm text-ink-muted">{formatNumber(perf.windows[span].buckets)} host-buckets scored.</p>
          <WindowSummary summary={perf.windows[span]} targets={perf.targets} />
        </section>
      ) : null}

      {perf?.daily?.length ? <DailyTrend daily={perf.daily} targets={perf.targets} /> : null}

      <section className="border-t border-rule pt-6" aria-label="Model versions">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold text-ink">Versions</h2>
            <p className="mt-1 text-sm text-ink-muted">How a retrained candidate gets its score:</p>
            <ol className="mt-1 max-w-3xl list-decimal space-y-1 pl-5 text-sm text-ink-muted">
              <li>It is trained on the clean history before the last week, with the buckets the rules call critical left out, so it learns what normal looks like for each host.</li>
              <li>The last week is held out. The candidate and the model it would replace both score that week, on the same hosts, against the critical-state rules.</li>
              <li>Both are also replayed on the incidents operators labelled real or false alarm.</li>
              <li>
                The verdict is Worse if its F1 drops, its false-positive rate goes over the {perf ? `${formatRate(perf.targets.max_fpr, 0)} ` : ''}target and above
                the current model's, or it misses a labelled real incident the current model catches; Mixed if its false-positive rate
                is higher or it flags more labelled false alarms; otherwise Better.
              </li>
            </ol>
            <p className="mt-1 max-w-3xl text-sm text-ink-muted">Nothing changes until someone promotes it. Promoting a Worse candidate needs a written reason, kept in the audit log.</p>
            {counterLine ? <p className="mt-1 text-sm font-semibold text-ink">{counterLine}</p> : null}
            <p className="mt-1 text-sm text-ink-muted">{LABELS_CHECK_NOT_TRAIN}</p>
          </div>
          {canRetrain && confirmingRetrain ? (
            <div role="alertdialog" aria-label="Confirm retrain" className="max-w-md space-y-2">
              <p className="text-sm text-ink">Train a candidate on the data before the last week, then score it and the current model on that week. The current model is unchanged until someone promotes the candidate.</p>
              <div className="flex gap-2">
                <Button disabled={pending} onClick={() => { setConfirmingRetrain(false); void act(startRetrain, 'Retrain started. The candidate appears here when it finishes, in a few minutes.') }}>Start retrain</Button>
                <Button variant="ghost" onClick={() => setConfirmingRetrain(false)}>Cancel</Button>
              </div>
            </div>
          ) : canRetrain ? (
            <Button onClick={() => setConfirmingRetrain(true)} disabled={pending || training}>
              <RefreshCw aria-hidden="true" size={16} strokeWidth={1.5} className={training ? 'motion-safe:animate-spin' : undefined} />{training ? 'Training…' : 'Retrain'}
            </Button>
          ) : null}
        </div>
        {models.error ? <ErrorState message={models.error} hint="The monitoring service may be starting up or unreachable." onRetry={() => void models.reload()} /> : null}
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Version</th>
                <th>Status</th>
                <th>Score on the held-out week</th>
                {canRetrain ? <th><span className="sr-only">Actions</span></th> : null}
              </tr>
            </thead>
            {versions.map((v) => {
                const verdict = v.verdict ?? null
                const labelLine = v.holdout ? holdoutLabelLine(v.holdout.labelled) : null
                const open = v.status === 'candidate' && confirming === v.version
                const impactOpen = v.promoted_at != null && opened.includes(v.version)
                const detail = open || impactOpen || v.holdout != null || verdict !== null
                const tight = detail ? 'border-b-0 pb-1' : undefined
                return (
                <tbody key={v.version} id={`version-${v.version}`}>
                <tr>
                  <td className={tight}>
                    <p className="font-semibold text-ink">{v.version}</p>
                    {v.promoted_at ? (
                      <button type="button" className="mt-1 inline-flex cursor-pointer items-center gap-1 text-xs font-semibold text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" aria-expanded={impactOpen} aria-label={`What ${v.version} did`} onClick={() => setOpened((now) => (now.includes(v.version) ? now.filter((n) => n !== v.version) : [...now, v.version]))}>
                        {impactOpen ? <ChevronDown aria-hidden="true" size={14} strokeWidth={1.5} /> : <ChevronRight aria-hidden="true" size={14} strokeWidth={1.5} />}
                        Before and after
                      </button>
                    ) : null}
                    {v.created_at ? <p className="text-xs text-ink-muted">{when(v.created_at)}{v.promoted_by ? ` · promoted by ${v.promoted_by}` : ''}</p> : null}
                    {v.promote_reason ? <p className="max-w-xs text-xs text-ink-muted">Reason: {v.promote_reason}</p> : null}
                  </td>
                  <td className={tight}><StatusBadge tone={statusTone[v.status]}>{v.status}</StatusBadge>{v.status === 'failed' ? <p className="mt-1 max-w-xs text-xs text-critical">{retrainFailureText(v.error ?? '')}</p> : v.error ? <p className="mt-1 max-w-xs text-xs text-critical">{v.error}</p> : null}</td>
                  <td className={cn('text-ink', tight)}><HoldoutCell m={v.holdout?.candidate} /></td>
                  {canRetrain ? (
                    <td className={cn('text-right whitespace-nowrap', tight)}>
                      {v.status === 'candidate' && !open ? (
                        <Button variant="secondary" size="sm" disabled={pending} onClick={() => {
                          if (verdict === 'worse') { setPromoteReason(''); setConfirming(v.version) } else void act(() => promoteModel(v.version), `${v.version} is now the model prediction serves, from its next batch.`)
                        }}>
                          <ArrowUpCircle aria-hidden="true" size={14} strokeWidth={1.5} />Promote
                        </Button>
                      ) : null}
                    </td>
                  ) : null}
                </tr>
                {detail ? (
                  <tr>
                    <td colSpan={canRetrain ? 4 : 3} className="pt-0">
                      {verdict ? <div className="flex items-center gap-2 text-xs"><span className="text-ink-muted">Verdict</span><StatusBadge tone={verdictTone[verdict]}>{verdictText[verdict]}</StatusBadge></div> : null}
                      {(v.reasons ?? []).map((reason) => <p key={reason} className="text-xs text-ink-muted">{reason}</p>)}
                      {v.holdout ? <div className="mt-1 text-xs text-ink-muted">Model it replaces, {v.holdout.current.version}: <HoldoutLine m={v.holdout.current} /></div> : null}
                      {labelLine ? <p className="mt-1 text-xs text-ink">{labelLine}</p> : null}
                      {impactOpen ? <div className="mt-3"><ModelImpact version={v.version} /></div> : null}
                      {canRetrain && open ? (
                        <div role="alertdialog" aria-label="Confirm promote" className="mt-3 max-w-md space-y-2">
                          <p className="text-sm font-semibold text-ink">Promote a model that scored worse?</p>
                          <p className="text-xs text-ink-muted">Your reason is stored with the version and recorded in the audit log.</p>
                          <label className="eyebrow block" htmlFor="promote-reason">
                            Reason
                            <input id="promote-reason" className="input mt-1" minLength={10} maxLength={500} placeholder="Why, at least 10 characters" value={promoteReason} onChange={(event) => setPromoteReason(event.target.value)} />
                          </label>
                          <div className="flex flex-wrap gap-2">
                            <Button size="sm" disabled={pending || promoteReason.trim().length < 10} onClick={() => { setConfirming(null); void act(() => promoteModel(v.version, promoteReason.trim()), `${v.version} is now the model prediction serves, from its next batch.`) }}>Promote anyway</Button>
                            <Button variant="ghost" size="sm" onClick={() => setConfirming(null)}>Cancel</Button>
                          </div>
                        </div>
                      ) : null}
                    </td>
                  </tr>
                ) : null}
                </tbody>
                )
              })}
          </table>
        </div>
      </section>

      <RcaAccuracy />
    </div>
  )
}
