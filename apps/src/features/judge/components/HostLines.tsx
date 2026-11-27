import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../../../shared/ui/Button'
import { applyReason, canApply, evidenceText, type HostSuggestion, MIN_LABELS, withOverride, withoutOverride } from '../HostLines'
import { type Policy, saveErrorText, savePolicy } from '../JudgeApi'

type Notice = { tone: 'error' | 'positive'; text: string }
// One change waiting for the confirm click: what it says and the line to save.
type Pending = { host: string; text: string; reason: string; overrides: Record<string, number> }

/**
 * Per-host lines: the hosts that have their own, and what the labels suggest. Buttons are admins only.
 * `only="suggestions"` is the Report's version: just the hosts the labels give a line for, ready to approve, with
 * the global line, host lines and history a link away on the Thresholds page.
 */
export function HostLines({ current, suggestions: all, canWrite, onSaved, only }: { current: Policy; suggestions: HostSuggestion[]; canWrite: boolean; onSaved: () => void; only?: 'suggestions' }) {
  const brief = only === 'suggestions'
  const suggestions = brief ? all.filter((s) => s.suggested_threshold !== null) : all
  const collecting = all.length - suggestions.length
  const [pending, setPending] = useState<Pending | null>(null)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)
  const { confirm_threshold: global, host_overrides: overrides } = current.policy
  const own = Object.entries(overrides).sort(([a], [b]) => a.localeCompare(b))

  function ask(host: string, text: string, reason: string, next: Record<string, number>) {
    setNotice(null)
    setPending({ host, text, reason, overrides: next })
  }

  async function save() {
    if (!pending) return
    const change = pending
    setPending(null)
    setSaving(true)
    try {
      const saved = await savePolicy({ confirm_threshold: global, host_overrides: change.overrides, expected_version: current.version, reason: change.reason })
      setNotice({ tone: 'positive', text: `Saved as version ${saved.version}. It applies from the next flagged host; past verdicts keep their outcome.` })
    } catch (cause) {
      setNotice({ tone: 'error', text: saveErrorText(cause) })
    } finally {
      setSaving(false)
      onSaved()
    }
  }

  return (
    <section className={brief ? undefined : 'border-t border-rule pt-6'} aria-label={brief ? 'Suggested host lines' : 'Per-host lines'}>
      {brief ? (
        <>
          <h3 className="text-base font-semibold text-ink">Suggested host lines</h3>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">
            A host with labelled false alarms can get its own, stricter line, so fewer of its flags become incidents. A line is
            only suggested if every alert labelled real would still be confirmed. Suggestions come from every label on record,
            not only this period, and never apply on their own.{' '}
            <Link className="font-semibold text-ink hover:underline" to="/thresholds">All lines and their history</Link>
          </p>
        </>
      ) : (
        <>
          <h2 className="text-base font-semibold text-ink">Per-host lines</h2>
          <p className="mt-1 max-w-2xl text-sm text-ink-muted">
            A host can have its own confirm threshold instead of the global {global.toFixed(2)}. Suggestions come from the alerts
            operators labelled real incident or false alarm, and never apply on their own.
          </p>
        </>
      )}

      {notice ? (
        <p className={`mt-4 p-4 font-semibold ${notice.tone === 'error' ? 'bg-critical-surface text-critical' : 'bg-positive-surface text-positive'}`} role={notice.tone === 'error' ? 'alert' : 'status'}>
          {notice.text}
        </p>
      ) : null}

      {brief ? null : <h3 className="mt-6 text-sm font-semibold text-ink">Hosts with their own line</h3>}
      {brief ? null : own.length === 0 ? (
        <p className="mt-2 text-sm text-ink-muted">None: every host uses the global line.</p>
      ) : (
        <div className="mt-2 overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Host</th>
                <th className="text-right">Line</th>
                <th className="text-right">Global</th>
                {canWrite ? <th><span className="sr-only">Actions</span></th> : null}
              </tr>
            </thead>
            <tbody>
              {own.map(([host, line]) => (
                <tr key={host}>
                  <td className="font-semibold">{host}</td>
                  <td className="text-right">{line.toFixed(2)}</td>
                  <td className="text-right text-ink-muted">{global.toFixed(2)}</td>
                  {canWrite ? (
                    <td className="text-right">
                      <Button variant="ghost" size="sm" disabled={saving} aria-label={`Remove the line for ${host}`}
                        onClick={() => ask(host, `${host}: ${line.toFixed(2)} → global ${global.toFixed(2)}: the host goes back to the line every other host uses.`, `Remove the line for ${host}`, withoutOverride(overrides, host))}>
                        Remove
                      </Button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {brief ? null : <h3 className="mt-6 text-sm font-semibold text-ink">Suggested from labels</h3>}
      {suggestions.length === 0 ? (
        <p className="mt-2 max-w-2xl text-sm text-ink-muted">
          {brief
            ? `No changes suggested.${collecting > 0 ? ` ${collecting} ${collecting === 1 ? 'host is' : 'hosts are'} still collecting labels.` : ''} A host needs ${MIN_LABELS} labelled alerts before a line is suggested for it.`
            : `No suggestions yet. No alert has been labelled: open an incident and mark it a real incident or a false alarm. A host needs ${MIN_LABELS} labels before a line is suggested for it.`}
        </p>
      ) : (
        <div className="mt-2 overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Host</th>
                <th className="text-right">Now</th>
                <th className="text-right">Suggested</th>
                <th>Evidence</th>
                {canWrite ? <th><span className="sr-only">Actions</span></th> : null}
              </tr>
            </thead>
            <tbody>
              {suggestions.map((s) => (
                <tr key={s.host}>
                  <td className="font-semibold">{s.host}</td>
                  <td className="text-right">{s.current_threshold.toFixed(2)}</td>
                  <td className="text-right">{s.suggested_threshold === null ? '—' : s.suggested_threshold.toFixed(2)}</td>
                  <td className="text-ink-muted">{evidenceText(s)}</td>
                  {canWrite ? (
                    <td className="text-right">
                      {canApply(s) && s.suggested_threshold !== null ? (
                        <Button variant="secondary" size="sm" disabled={saving} aria-label={`Apply ${s.suggested_threshold.toFixed(2)} to ${s.host}`}
                          onClick={() => ask(s.host, `${s.host}: ${s.current_threshold.toFixed(2)} → ${s.suggested_threshold!.toFixed(2)}: ${evidenceText(s)}.`, applyReason(s.labels_used), withOverride(overrides, s.host, s.suggested_threshold!))}>
                          Apply
                        </Button>
                      ) : null}
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {pending ? (
        <div role="alertdialog" aria-label="Confirm host line change" className="mt-6 space-y-3 border border-line p-4">
          <p className="font-semibold text-ink">{pending.text}</p>
          <p className="text-sm text-ink-muted">Reason: {pending.reason}</p>
          <div className="flex gap-2">
            <Button type="button" onClick={() => void save()}>Confirm change</Button>
            <Button type="button" variant="ghost" onClick={() => setPending(null)}>Cancel</Button>
          </div>
        </div>
      ) : null}
    </section>
  )
}
