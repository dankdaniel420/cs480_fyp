import { ChevronDown, ChevronRight, History } from 'lucide-react'
import { Fragment, type FormEvent, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { StatBlock } from '../../shared/ui/StatBlock'
import { ErrorState, LoadingState } from '../../shared/ui/States'
import { useCan } from '../auth/AuthStore'
import { thresholdChangeText } from './ThresholdChange'
import { HostLines } from './components/HostLines'
import { ThresholdImpact } from './components/ThresholdImpact'
import { WhatIfPanel } from './components/WhatIfPanel'
import { type ScoreSource, useScores } from './UseScores'
import { candidateLine, confirmSentence } from './WhatIf'
import { fetchPolicy, fetchPolicyHistory, fetchPolicySuggestions, type Policy, savePolicy, saveErrorText } from './JudgeApi'

type Notice = { tone: 'error' | 'positive'; text: string }

type EditorProps = {
  current: Policy
  onSaved: () => void
  /** The candidate line: the page owns it, so the histogram, the slider and this box agree. */
  value: string
  onValue: (value: string) => void
  /** What the change would have done to the last 28 days, repeated in the confirm. */
  whatIf: string | null
  draft: { reason: string; key: number }
}

function PolicyEditor({ current, onSaved, value, onValue: setValue, whatIf, draft }: EditorProps) {
  const [reason, setReason] = useState(draft.reason)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [pending, setPending] = useState(false)
  const [confirming, setConfirming] = useState(false)

  // Submitting validates and asks; the confirm button saves.
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const threshold = Number(value)
    if (!(threshold > 0 && threshold < 1)) return setNotice({ tone: 'error', text: 'The threshold must be between 0 and 1, not equal to either.' })
    if (reason.trim().length < 10) return setNotice({ tone: 'error', text: 'Give a reason of at least 10 characters: it goes in the history everyone can see.' })
    setNotice(null)
    setConfirming(true)
  }

  async function save() {
    const threshold = Number(value)
    setConfirming(false)
    setPending(true)
    setNotice(null)
    try {
      // The page edits only the global threshold; host overrides carry over.
      const saved = await savePolicy({ ...current.policy, confirm_threshold: threshold, expected_version: current.version, reason: reason.trim() })
      setNotice({ tone: 'positive', text: `Saved as version ${saved.version}. It applies from the next flagged host; past verdicts keep their outcome.` })
      setReason('')
    } catch (cause) {
      setNotice({ tone: 'error', text: saveErrorText(cause) })
    } finally {
      setPending(false)
      onSaved()
    }
  }

  return (
    <form className="border-t border-rule pt-6" onSubmit={submit} aria-label="Change thresholds">
      <p className="eyebrow">Admin</p>
      <h2 className="mt-1 text-base font-semibold text-ink">Change the confirm threshold</h2>
      <div className="mt-4 grid gap-4 md:grid-cols-[12rem_1fr]">
        <label className="eyebrow block" htmlFor="confirm-threshold">
          Confirm threshold
          <input id="confirm-threshold" className="input mt-2" type="number" inputMode="decimal" step="0.01" min="0.01" max="0.99" required value={value} onChange={(event) => setValue(event.target.value)} />
        </label>
        <label className="eyebrow block" htmlFor="change-reason">
          Reason
          <input id="change-reason" className="input mt-2" minLength={10} maxLength={500} required placeholder="Why this value, e.g. the target it meets" value={reason} onChange={(event) => setReason(event.target.value)} />
        </label>
      </div>
      {notice?.tone === 'error' ? <div className="mt-4"><ErrorState message={notice.text} /></div> : null}
      {notice && notice.tone !== 'error' ? <p className="mt-4 bg-positive-surface p-4 font-semibold text-positive" role="status">{notice.text}</p> : null}
      {confirming ? (
        <div role="alertdialog" aria-label="Confirm threshold change" className="mt-6 space-y-3 bg-panel p-4">
          <p className="font-semibold text-ink">{thresholdChangeText(current.policy.confirm_threshold, Number(value), whatIf)}</p>
          <p className="text-sm text-ink-muted">Reason: {reason.trim()}</p>
          <div className="flex gap-2">
            <Button type="button" onClick={() => void save()}>Confirm change</Button>
            <Button type="button" variant="ghost" onClick={() => setConfirming(false)}>Cancel</Button>
          </div>
        </div>
      ) : (
        <Button className="mt-6" type="submit" disabled={pending}>{pending ? 'Saving…' : 'Save as a new version'}</Button>
      )}
    </form>
  )
}

export function ThresholdsPage() {
  const canWrite = useCan('thresholds:write')
  const when = useFormatTime()
  const current = usePolledData(fetchPolicy, POLL_INTERVAL_MS)
  const history = usePolledData(fetchPolicyHistory, POLL_INTERVAL_MS)
  const suggestions = usePolledData(fetchPolicySuggestions, POLL_INTERVAL_MS)
  // A restore refills the editor; the key remounts it with the old reason.
  const [draft, setDraft] = useState({ reason: '', key: 0 })
  // The candidate line: null until someone moves it, then the editor, the slider and the histogram share it.
  const [candidate, setCandidate] = useState<string | null>(null)
  const [source, setSource] = useState<ScoreSource>('all')
  const [opened, setOpened] = useState<number[]>([])
  const scores = useScores(source)
  const editor = useRef<HTMLDivElement>(null)
  const policy = current.data
  const value = candidate ?? (policy ? String(policy.policy.confirm_threshold) : '')
  const reload = () => {
    void current.reload()
    void history.reload()
    void suggestions.reload()
    void scores.reload()
  }

  function restore(old: Policy) {
    setCandidate(String(old.policy.confirm_threshold))
    setDraft({ reason: `Restore version ${old.version}`, key: draft.key + 1 })
    editor.current?.scrollIntoView({ block: 'center' })
  }

  const fresh = scores.data !== null && (scores.data.source ?? 'all') === source ? scores.data : null
  const toggle = (version: number) => setOpened((now) => (now.includes(version) ? now.filter((v) => v !== version) : [...now, version]))

  return (
    <div className="space-y-8">
      <PageHeader section="Alert adjudication" title="Confirmation thresholds" />
      <p className="max-w-2xl text-ink-muted">
        Each model decides for itself what to flag. This line decides which of those flags become confirmed incidents that
        need an owner: a flag scoring at or above it is confirmed; below it, the verdict is inconclusive and left for a person.
        Every change is kept, with who made it and why.
      </p>
      <p className="max-w-2xl text-sm text-ink-muted">
        Day to day, approve the host lines the labels suggest in the{' '}
        <Link className="font-semibold text-ink hover:underline" to="/report#report-noise">Report's Alert noise section</Link>
        . Change the line here to override them. The line is shared by every model, though each scores on its own scale.
      </p>
      <p className="max-w-2xl text-sm text-ink-muted">
        What it sorts right now:{' '}
        <Link className="font-semibold text-ink hover:underline" to="/judge?status=open&severity=inconclusive">open inconclusive incidents</Link>
        {' '}and{' '}
        <Link className="font-semibold text-ink hover:underline" to="/judge?status=open&severity=confirmed">open confirmed incidents</Link>.
      </p>

      {current.error ? <ErrorState message={current.error} hint="The judge service may be starting up or unreachable." onRetry={reload} /> : null}
      {policy === null && !current.error ? <LoadingState label="Loading thresholds…" slowHint="The judge service is slow to respond." /> : null}

      {policy ? (
        <section aria-label="Current thresholds">
          <StatBlock
            label="In force"
            value={policy.policy.confirm_threshold.toFixed(2)}
            detail={`Confirm threshold · version ${policy.version}`}
          />
          <p className="mt-4 text-ink-muted">Set by {policy.changed_by_name} on {when(policy.created_at)}: “{policy.reason}”</p>
        </section>
      ) : null}

      {policy ? (
        <WhatIfPanel
          histogram={scores.data}
          error={scores.error}
          onRetry={() => void scores.reload()}
          value={value}
          onValue={setCandidate}
          source={source}
          onSource={setSource}
          canWrite={canWrite}
        />
      ) : null}

      {policy && canWrite ? (
        <div ref={editor}>
          <PolicyEditor key={draft.key} current={policy} onSaved={reload} value={value} onValue={setCandidate} whatIf={confirmSentence(fresh, candidateLine(value), source)} draft={draft} />
        </div>
      ) : null}

      {/* An older judge without the route returns an error: the section is simply not shown. */}
      {policy && suggestions.data ? <HostLines current={policy} suggestions={suggestions.data.suggestions} canWrite={canWrite} onSaved={reload} /> : null}

      {history.data ? (
        <section className="border-t border-rule pt-6" aria-label="Threshold history">
          <h2 className="flex items-center gap-2 text-base font-semibold text-ink"><History aria-hidden="true" size={16} strokeWidth={1.5} />History</h2>
          <div className="mt-4 overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Threshold</th>
                  <th>When and who</th>
                  <th>Reason</th>
                  {canWrite ? <th><span className="sr-only">Actions</span></th> : null}
                </tr>
              </thead>
              <tbody>
                {history.data.map((entry) => {
                  const open = opened.includes(entry.version)
                  return (
                    <Fragment key={entry.version}>
                      <tr>
                        <td className="font-semibold">
                          <button type="button" className="inline-flex cursor-pointer items-center gap-1 font-semibold text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" aria-expanded={open} aria-label={`What version ${entry.version} did`} onClick={() => toggle(entry.version)}>
                            {open ? <ChevronDown aria-hidden="true" size={16} strokeWidth={1.5} /> : <ChevronRight aria-hidden="true" size={16} strokeWidth={1.5} />}
                            v{entry.version}
                          </button>
                        </td>
                        <td>{entry.policy.confirm_threshold.toFixed(2)}</td>
                        <td className="min-w-28 text-ink-muted">{when(entry.created_at)}<br />{entry.changed_by_name}</td>
                        <td className="text-ink-muted">{entry.reason}</td>
                        {canWrite ? (
                          <td className="text-right">
                            {entry.version !== policy?.version ? (
                              <Button variant="ghost" size="sm" onClick={() => restore(entry)} aria-label={`Restore version ${entry.version}`}>
                                Restore
                              </Button>
                            ) : null}
                          </td>
                        ) : null}
                      </tr>
                      {open ? (
                        <tr>
                          <td colSpan={canWrite ? 5 : 4}><ThresholdImpact version={entry.version} /></td>
                        </tr>
                      ) : null}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </div>
  )
}
