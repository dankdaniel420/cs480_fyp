import { Pencil } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { Button } from '../../shared/ui/Button'
import { Select } from '../../shared/ui/Select'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { useCan } from '../auth/AuthStore'
import { causeLabels, fetchRating, type LikelyCause, type Rca, type RcaRatingBody, type RcaRatingRecord, saveRating } from './RcaApi'
import { offerCauses, ratedText } from './RcaFeedback'

const MAX_NOTE = 500

/**
 * Operators say whether an RCA named the right cause. One click saves; Wrong
 * then offers the real cause and a note as a second save. Viewers only see the
 * result. The rating loads once, it is not polled.
 */
export function RcaRating({ rca }: { rca: Rca }) {
  const canRate = useCan('alerts:feedback')
  const formatTime = useFormatTime()
  const [rating, setRating] = useState<RcaRatingRecord | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [followUp, setFollowUp] = useState(false)
  const [cause, setCause] = useState('')
  const [note, setNote] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    let cancelled = false
    fetchRating(rca.id)
      .then((body) => {
        if (!cancelled) setRating(body.rating)
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : 'Could not load the rating')
      })
      .finally(() => {
        if (!cancelled) setLoaded(true)
      })
    return () => {
      cancelled = true
    }
  }, [rca.id])

  async function save(body: RcaRatingBody) {
    setSaving(true)
    setError(null)
    try {
      setRating(await saveRating(rca.id, body))
      setEditing(false)
      return true
    } catch (cause) {
      // The cause and note stay as typed so the operator can correct and retry.
      setError(cause instanceof Error ? cause.message : 'Could not save the rating')
      return false
    } finally {
      setSaving(false)
    }
  }

  async function rate(value: 'right' | 'wrong') {
    if (value === 'wrong' && rating?.rating === 'wrong') {
      // Already wrong: open the follow-up on what was saved instead of wiping it.
      setCause(rating.correct_cause ?? '')
      setNote(rating.note ?? '')
      setFollowUp(true)
      setEditing(false)
      return
    }
    if (await save({ rating: value })) {
      setCause('')
      setNote('')
      setFollowUp(value === 'wrong')
    }
  }

  async function saveFollowUp() {
    const body: RcaRatingBody = { rating: 'wrong' }
    if (cause) body.correct_cause = cause as LikelyCause
    if (note.trim()) body.note = note.trim()
    if (await save(body)) setFollowUp(false)
  }

  if (!loaded) return null
  if (!rating && !canRate) {
    // A failed load is not "not rated": say nothing rather than something false.
    if (error) return null
    return <p className="mt-4 border-t border-rule pt-3 text-xs text-ink-muted">Not rated yet. Only operators and admins can rate this.</p>
  }

  const errorLine = error ? <p className="mt-1 text-xs text-critical" role="alert">{error}</p> : null

  if (rating && !editing) {
    return (
      <div className="mt-4 border-t border-rule pt-3 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="eyebrow">Rating</span>
          <StatusBadge tone={rating.rating === 'right' ? 'positive' : 'warning'}>
            {ratedText(rating.rating, rating.correct_cause ? causeLabels[rating.correct_cause] : null)}
          </StatusBadge>
          <span className="text-ink-muted">{rating.actor_name} · {formatTime(rating.updated_at)}</span>
          {canRate && !followUp ? (
            <Button variant="secondary" size="sm" onClick={() => { setError(null); setEditing(true) }}>
              <Pencil aria-hidden="true" size={14} strokeWidth={1.5} />
              Change
            </Button>
          ) : null}
        </div>
        {rating.note ? <p className="mt-1 text-sm text-ink-muted">{rating.note}</p> : null}
        {canRate && followUp ? (
          <div className="mt-3 max-w-md space-y-2">
            <Select
              label="What was the cause?"
              value={cause}
              onChange={setCause}
              options={offerCauses(Object.keys(causeLabels), rca.likely_cause).map((value) => ({ value, label: causeLabels[value as LikelyCause] }))}
            />
            <textarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              maxLength={MAX_NOTE}
              rows={2}
              placeholder="Add a note (optional)"
              aria-label="Rating note"
              className="input h-auto min-h-24 cursor-text py-2"
            />
            <p className="text-right text-xs text-ink-muted">{note.length}/{MAX_NOTE}</p>
            <Button variant="secondary" size="sm" disabled={saving || (!cause && !note.trim())} onClick={() => void saveFollowUp()}>Save</Button>
          </div>
        ) : null}
        {errorLine}
      </div>
    )
  }

  return (
    <div className="mt-4 border-t border-rule pt-3 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <span className="eyebrow">Was this the cause?</span>
        <Button variant="secondary" size="sm" disabled={saving} onClick={() => void rate('right')}>Right</Button>
        <Button variant="secondary" size="sm" disabled={saving} onClick={() => void rate('wrong')}>Wrong</Button>
        {editing ? <Button variant="ghost" size="sm" disabled={saving} onClick={() => { setEditing(false); setError(null) }}>Cancel</Button> : null}
      </div>
      {errorLine}
    </div>
  )
}
