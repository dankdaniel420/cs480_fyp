import { apiGet, apiSend } from '../../shared/lib/Api'
import { type FeedbackLabel, JUDGE_API, type Snooze, type Verdict } from '../judge/JudgeApi'

export type Totals = {
  confirmed: number
  unconfirmed: number
  labelled: number
  acknowledged: number
  median_ack_minutes: number | null
  open_unowned: number
}

export type OpenRow = {
  incident_id: string
  host: string
  severity: Verdict
  opened_at: string
  owner_name: string | null
  snooze: Snooze | null
  last_comment: string | null
  last_comment_by: string | null
}

export type ResolvedRow = {
  incident_id: string
  host: string
  severity: Verdict
  resolved_at: string
  resolution: 'quiet' | 'manual'
  resolved_by_name: string | null
  /** null: not labelled yet. Never inferred from a breach that followed. */
  label: FeedbackLabel | null
}

export type SnoozedHost = Snooze & { host: string }

export type HandoverSummary = {
  since: string
  until: string
  totals: Totals
  open: OpenRow[]
  resolved: ResolvedRow[]
  snoozed: SnoozedHost[]
}

export type Handover = {
  id: string
  created_at: string
  by_id: string
  by_name: string
  since: string
  note: string
  summary: HandoverSummary
}

/** Since the last handover (or 12 hours ago), as it stands now. */
export function fetchHandoverSummary() {
  return apiGet<HandoverSummary>(`${JUDGE_API}/handover/summary`, 'Could not load the handover summary')
}

/** Newest first. */
export function fetchHandovers(limit = 6) {
  return apiGet<Handover[]>(`${JUDGE_API}/handovers?limit=${limit}`, 'Could not load the handovers')
}

export function createHandover(note: string) {
  return apiSend<Handover>('POST', `${JUDGE_API}/handovers`, { note: note.trim() }, 'Could not save the handover')
}
