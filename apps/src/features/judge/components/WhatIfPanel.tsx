import * as Slider from 'radix-ui/slider'
import { Select } from '../../../shared/ui/Select'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import type { ScoreHistogram as Histogram } from '../WhatIf'
import { candidateLine, limitsText, missedReal, whatIfText, windowText } from '../WhatIf'
import type { ScoreSource } from '../UseScores'
import { ScoreHistogram } from './ScoreHistogram'

const SOURCES: { value: ScoreSource; label: string }[] = [
  { value: 'all', label: 'All models' },
  { value: 'detection', label: 'Detection' },
  { value: 'prediction', label: 'Prediction' },
  { value: 'forecasting', label: 'Forecasting' },
]

type Props = {
  histogram: Histogram | null
  error: string | null
  onRetry: () => void
  /** The editor's text: the candidate line. */
  value: string
  onValue: (value: string) => void
  source: ScoreSource
  onSource: (source: ScoreSource) => void
  /** Admins move the candidate; everyone else sees the line and the bars. */
  canWrite: boolean
}

/**
 * The scores the line cuts, and what a candidate line would have done to them. Dragging only re-sums the bins already
 * fetched; the judge is asked again only when the model changes.
 */
export function WhatIfPanel({ histogram, error, onRetry, value, onValue, source, onSource, canWrite }: Props) {
  // The old chart stays up while another model's loads, marked as busy.
  const stale = histogram !== null && (histogram.source ?? 'all') !== source
  const candidate = canWrite ? candidateLine(value) : null
  const live = histogram && !stale ? histogram : null
  const sentence = live && candidate !== null ? whatIfText(live.bins, live.current, candidate) : null
  const misses = live && candidate !== null ? missedReal(live.bins, live.current, candidate) : 0
  const shown = candidate ?? histogram?.current ?? 0.5

  return (
    <section className="border-t border-rule pt-6" aria-label="What a different line would do" aria-busy={stale}>
      <h2 className="text-base font-semibold text-ink">What a different line would do</h2>
      <p className="mt-1 max-w-2xl text-sm text-ink-muted">
        The last 28 days of incidents by the highest score a model gave them, as today’s line would judge them.
        {canWrite ? ' Move the candidate line to see what it would have changed; nothing is saved until you save it below.' : ''}
      </p>

      <div className="mt-4 max-w-48">
        <p className="eyebrow">Scored by</p>
        <Select className="mt-2" label="Scored by" value={source} options={SOURCES} onChange={(next) => onSource(next as ScoreSource)} />
      </div>

      {error ? (
        <div className="mt-4">
          <ErrorState message={error} hint="The judge service may be starting up, or it may not have this read yet." onRetry={onRetry} />
        </div>
      ) : null}
      {histogram === null && !error ? <div className="mt-4"><LoadingState label="Loading incident scores…" slowHint="The judge service is slow to respond." /></div> : null}

      {histogram ? (
        <div className="mt-4 space-y-4">
          <ScoreHistogram histogram={histogram} candidate={candidate} />
          <p className="max-w-3xl text-sm text-ink">{windowText(histogram)}</p>

          {canWrite ? (
            <div className="max-w-xl">
              <p className="eyebrow">Candidate line</p>
              <div className="mt-2 flex items-center gap-4">
                <Slider.Root
                  className="relative flex h-5 w-full touch-none items-center select-none"
                  min={1}
                  max={99}
                  step={1}
                  value={[Math.round(shown * 100)]}
                  onValueChange={([next]) => onValue((next / 100).toFixed(2))}
                >
                  <Slider.Track className="relative h-1 grow bg-panel">
                    <Slider.Range className="absolute h-full bg-ink" />
                  </Slider.Track>
                  <Slider.Thumb aria-label="Candidate confirm threshold" className="block size-4 cursor-pointer rounded-sm border border-ink bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" />
                </Slider.Root>
                <span className="w-10 text-right font-semibold tabular-nums text-ink">{shown.toFixed(2)}</span>
              </div>
            </div>
          ) : null}

          {sentence ? (
            <p className={misses > 0 ? 'max-w-3xl bg-warning-surface p-4 font-semibold text-warning' : 'max-w-3xl bg-panel p-4 font-semibold text-ink'} aria-live="polite">
              {sentence}
            </p>
          ) : null}

          <ul className="max-w-3xl space-y-1 text-xs text-ink-muted">
            {limitsText(histogram.source, histogram.excluded_hosts, histogram.unscored).map((line) => <li key={line}>{line}</li>)}
          </ul>
        </div>
      ) : null}
    </section>
  )
}
