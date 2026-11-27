import { Pencil } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { Button } from '../../../shared/ui/Button'
import { type StatusTone, StatusBadge } from '../../../shared/ui/StatusBadge'
import { type Evidence, fetchFeedback, fetchLabelSummary, submitFeedback, type FeedbackLabel, type FeedbackRecord } from '../JudgeApi'
import { basisFor, breachHint, labelEffect, realButtonText } from '../Queue'

const MAX_NOTE = 500

const labelMeta: Record<FeedbackLabel, { text: string; tone: StatusTone }> = {
  real_incident: { text: 'Real incident', tone: 'critical' },
  false_alarm: { text: 'False alarm', tone: 'warning' },
}

type Props = {
  verdictId: string
  canFeedback: boolean
  // SCRUM-176 supplies this from a verdict's acknowledgement state. Until
  // acknowledgements exist the controls default to visible for permitted
  // users; see docs/archive/implementation/SCRUM_192_IMPLEMENTATION_NOTES.md for the recorded decision.
  acknowledged?: boolean
  /** The host, so a saved label can say what it counts towards. */
  host?: string
  /** A breach the readings show followed this incident: a head start, never a label. */
  suggestion?: Evidence | null
}

/**
 * The operator feedback controls on one verdict (SCRUM-192). Permitted users
 * label a verdict a real incident or false alarm with an optional note; after
 * a successful write the current label, its actor and time are shown with a
 * Change action. Viewers see the label without any controls.
 */
export function VerdictFeedback({ verdictId, canFeedback, acknowledged = true, host, suggestion = null }: Props) {
  const [feedback, setFeedback] = useState<FeedbackRecord | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [note, setNote] = useState('')
  const [saving, setSaving] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  // What the label just saved counts towards, from the judge's own counts.
  const [effect, setEffect] = useState<string | null>(null)
  const formatTime = useFormatTime()

  useEffect(() => {
    let cancelled = false
    fetchFeedback(verdictId)
      .then((body) => {
        if (!cancelled) setFeedback(body.feedback)
      })
      .catch((error: unknown) => {
        if (!cancelled) setLoadError(error instanceof Error ? error.message : 'Could not load feedback')
      })
      .finally(() => {
        if (!cancelled) setLoaded(true)
      })
    return () => {
      cancelled = true
    }
  }, [verdictId])

  const showControls = canFeedback && acknowledged !== false

  async function save(label: FeedbackLabel) {
    setSaving(true)
    setSubmitError(null)
    try {
      const updated = await submitFeedback(verdictId, label, note.trim() || null, basisFor(label, suggestion !== null))
      setFeedback(updated)
      setNote('')
      setEditing(false)
      // The label is saved either way; the line is only a courtesy.
      setEffect(host ? labelEffect((await fetchLabelSummary(host).catch(() => null))?.host ?? null) : null)
    } catch (error) {
      // 403/404/422/401 all surface as the service's own message. The note is
      // left untouched so the operator can correct and resubmit.
      setSubmitError(error instanceof Error ? error.message : 'Could not save feedback')
    } finally {
      setSaving(false)
    }
  }

  if (!loaded) {
    return <p className="text-xs text-ink-muted">Loading feedback…</p>
  }

  if (loadError) {
    return (
      <p className="text-xs text-ink-muted" role="alert">
        {loadError}
      </p>
    )
  }

  if (feedback && !editing) {
    const meta = labelMeta[feedback.label]
    return (
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="eyebrow">Feedback</span>
          <StatusBadge tone={meta.tone}>{meta.text}</StatusBadge>
          <span className="text-ink-muted">
            Set by {feedback.actor_name} · {formatTime(feedback.updated_at)} · revision {feedback.revision}
          </span>
          {feedback.note ? <p className="w-full text-sm text-ink-muted">{feedback.note}</p> : null}
          {effect ? <p className="w-full text-ink-muted" role="status">{effect}</p> : null}
        </div>
        {showControls ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setNote(feedback.note ?? '')
              setSubmitError(null)
              setEditing(true)
            }}
          >
            <Pencil aria-hidden="true" size={14} strokeWidth={1.5} />
            Change
          </Button>
        ) : null}
      </div>
    )
  }

  // Unlabelled, and the user cannot write: say why the section is empty.
  if (!canFeedback) {
    return <p className="text-xs text-ink-muted">Not labelled yet. Only operators and admins can label this.</p>
  }
  if (!showControls) {
    return null
  }

  return (
    <div>
      <p className="eyebrow">Feedback</p>
      {suggestion ? <p className="mt-1 text-xs text-ink-muted">{breachHint(formatTime(suggestion.breach_at))}</p> : null}
      <textarea
        value={note}
        onChange={(event) => setNote(event.target.value)}
        maxLength={MAX_NOTE}
        rows={2}
        placeholder="Add a note (optional)"
        aria-label="Feedback note"
        className="input mt-1 h-auto min-h-24 cursor-text py-2"
      />
      <p className="text-right text-xs text-ink-muted">
        {note.length}/{MAX_NOTE}
      </p>
      {submitError ? (
        <p className="mt-1 text-xs text-critical" role="alert">
          {submitError}
        </p>
      ) : null}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button variant="secondary" size="sm" disabled={saving} onClick={() => save('real_incident')}>
          {realButtonText(suggestion !== null)}
        </Button>
        <Button variant="secondary" size="sm" disabled={saving} onClick={() => save('false_alarm')}>
          False alarm
        </Button>
        {editing ? (
          <Button
            variant="ghost"
            size="sm"
            disabled={saving}
            onClick={() => {
              setEditing(false)
              setNote('')
              setSubmitError(null)
            }}
          >
            Cancel
          </Button>
        ) : null}
      </div>
    </div>
  )
}
