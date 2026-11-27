// Pure helpers for the incident's Activity panel: no app imports, so `node --test` can run them.

export type ActivityKind =
  | 'opened' | 'confirmed' | 'escalated' | 'went_quiet' | 'labelled' | 'acknowledged' | 'unacknowledged'
  | 'assigned' | 'commented' | 'resolved' | 'reopened' | 'snoozed' | 'unsnoozed'

/** `rated` never comes from the judge: the panel adds it from the RCA service's rating. */
export type ShownKind = ActivityKind | 'rated'

export type ActivityEntry<K extends string = ActivityKind> = {
  id: string
  kind: K
  /** Alert time. */
  at: string
  /** Null: the judge itself. */
  actor_name: string | null
  note: string | null
  meta: Record<string, string | number | null>
}

export type ShownEntry = ActivityEntry<ShownKind>

/** The part of an RCA rating the panel needs. */
export type RatingLike = { actor_name: string; rating: 'right' | 'wrong'; note: string | null; updated_at: string }

const capitalised = (text: unknown) => (typeof text === 'string' && text ? text[0].toUpperCase() + text.slice(1) : 'A model')
const score = (value: unknown) => (typeof value === 'number' ? value.toFixed(2) : '—')

/** One entry's sentence, split so the page can set the person's name in semibold. `actor` is null for the judge's own lines. */
export function describe(entry: ShownEntry, formatTime: (when: string) => string): { actor: string | null; text: string } {
  const who = entry.actor_name ?? 'Someone'
  const { meta } = entry
  switch (entry.kind) {
    case 'opened': return { actor: null, text: `Sentinel opened this: ${capitalised(meta.source)} flagged it at ${score(meta.score)}` }
    case 'confirmed': return { actor: null, text: 'Sentinel confirmed it' }
    case 'escalated': return { actor: null, text: `Sentinel escalated it: ${capitalised(meta.source)} scored ${score(meta.score)}` }
    case 'went_quiet': return { actor: null, text: 'Sentinel resolved it after 30 minutes with no flags' }
    case 'labelled': {
      const label = meta.label === 'false_alarm' ? 'False alarm' : 'Real incident'
      return { actor: who, text: `labelled it ${label}${meta.basis === 'suggested' ? ' (confirmed the suggestion)' : ''}` }
    }
    case 'rated': return { actor: who, text: `rated the root cause ${meta.rating === 'wrong' ? 'wrong' : 'right'}` }
    case 'acknowledged': return { actor: who, text: 'acknowledged it' }
    case 'unacknowledged': return { actor: who, text: 'un-acknowledged it' }
    case 'assigned': {
      const to = typeof meta.assignee_name === 'string' ? meta.assignee_name : 'someone'
      return { actor: who, text: to === entry.actor_name ? 'took it over' : `reassigned it to ${to}` }
    }
    case 'commented': return { actor: who, text: 'commented' }
    case 'resolved': return { actor: who, text: 'resolved it' }
    case 'reopened': return { actor: who, text: 'reopened it' }
    case 'snoozed': return { actor: who, text: `snoozed this host until ${typeof meta.until === 'string' ? formatTime(meta.until) : 'later'}` }
    case 'unsnoozed': return meta.cause === 'confirmed_alert' ? { actor: null, text: 'Snooze ended: a confirmed alert arrived' } : { actor: who, text: 'ended the snooze' }
  }
}

export const sentence = (entry: ShownEntry, formatTime: (when: string) => string) => {
  const { actor, text } = describe(entry, formatTime)
  return actor ? `${actor} ${text}` : text
}

/**
 * The judge's entries (oldest first) plus the RCA rating if there is one, newest first.
 * Entries at the same instant keep the judge's order, reversed with the rest.
 */
export function newestFirst(entries: ActivityEntry[], rating: RatingLike | null): ShownEntry[] {
  const all: ShownEntry[] = [...entries]
  if (rating) {
    all.push({ id: 'rated', kind: 'rated', at: rating.updated_at, actor_name: rating.actor_name, note: rating.note, meta: { rating: rating.rating } })
  }
  // Array.sort is stable: equal times stay in the judge's order, then the reverse flips them.
  return all.sort((a, b) => Date.parse(a.at) - Date.parse(b.at)).reverse()
}
