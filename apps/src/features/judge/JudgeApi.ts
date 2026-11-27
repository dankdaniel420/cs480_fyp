import { ApiError, apiGet, apiSend } from '../../shared/lib/Api'
import type { LeadTime } from '../dashboard/Outlook'
import type { HostSuggestion } from './HostLines'
import type { ActivityEntry } from './Activity'
import type { Assignee } from './Reassign'
import type { PolicyImpact, ScoreHistogram } from './WhatIf'

// No false positive: that is the user's call, not the judge's (not built yet).
export type Verdict = 'confirmed' | 'inconclusive'

export type JudgeResult = {
  id: string
  host: string
  verdict: Verdict
  reason: string
  confidence: number
  /** The flagging service's score the judge compared to the threshold; null on verdicts older than SCRUM-194. */
  score: number | null
  source_service: 'detection' | 'prediction' | 'forecasting'
  source_id: string
  created_at: string
  /** The policy version it was judged under; null for verdicts older than policies. */
  policy_version: number | null
  acknowledgement: Acknowledgement | null
  /** Null on verdicts from before incidents. */
  incident_id: string | null
  /** What it did to its host's incident: opened it, escalated it, or only repeated it. */
  incident_event: IncidentEvent | null
  /** Caused by a demo injection; absent on older judge builds. */
  simulated?: boolean
  /** Data time of the bucket the model flagged; null on verdicts from before it was sent. */
  observed_at?: string | null
}

export type IncidentEvent = 'opened' | 'escalated' | 'repeat'

/**
 * One host's run of flags, from the first until it went quiet or someone
 * resolved it. Ownership and labels are the incident's: acknowledging or
 * labelling any of its verdicts covers all of them.
 */
export type Incident = {
  id: string
  host: string
  status: 'open' | 'resolved'
  severity: Verdict
  opened_at: string
  last_flag_at: string
  confirmed_at: string | null
  flag_count: number
  peak_score: number
  sources: JudgeResult['source_service'][]
  /** The newest verdict that opened or escalated it: acknowledge and label through this one. */
  lead_verdict_id: string
  acknowledgement: Acknowledgement | null
  resolved_at: string | null
  resolution: 'quiet' | 'manual' | null
  resolved_by_name: string | null
  /** Caused by a demo injection; absent on older judge builds. */
  simulated?: boolean
  /** The earliest and latest data time among its flags; null when none carried one. */
  first_observed_at?: string | null
  last_observed_at?: string | null
  /** When a person last took it back to open from resolved. */
  reopened_at?: string | null
  /** The host's active snooze; absent or null when it is not snoozed. */
  snooze?: Snooze | null
}

/** A host snoozed: its inconclusive alerts and escalations notify nobody until `until`. */
export type Snooze = { until: string; reason: string; by_name: string; created_at: string }

/** A breach the readings show on the incident's host, overlapping its flags. A fact, never a label. */
export type Evidence = { kind: 'breach_followed'; episode_id: string; metric: string; breach_at: string }

export type IncidentDetail = { incident: Incident; verdicts: JudgeResult[]; evidence?: Evidence | null }

/** Someone has seen the verdict and owns it. Not a resolution and not a label. */
export type Acknowledgement = { by: string; by_name: string; at: string; note: string | null }

/** `host_overrides`: per-host thresholds; a host without one uses the global. */
export type PolicyDocument = { confirm_threshold: number; host_overrides: Record<string, number> }

export type Policy = {
  version: number
  policy: PolicyDocument
  changed_by: string | null
  changed_by_name: string
  reason: string
  created_at: string
}

// Operator feedback (SCRUM-191): an operator labels a verdict as a real
// incident or a false alarm. The judge keeps one current label per verdict.
export type FeedbackLabel = 'real_incident' | 'false_alarm'
export type FeedbackBasis = 'operator' | 'suggested'

export type FeedbackRecord = {
  verdict_id: string
  label: FeedbackLabel
  note: string | null
  /** `suggested`: made by confirming the pre-filled "breach followed" button. */
  basis?: FeedbackBasis
  actor_id: string
  actor_name: string
  revision: number
  created_at: string
  updated_at: string
}

export type VerdictFeedback = {
  verdict_id: string
  feedback: FeedbackRecord | null
}


// Judge verdicts are read through the gateway, same origin as /auth. Override
// VITE_JUDGE_API_URL to hit a judge service directly (e.g. http://localhost:8002).
export const JUDGE_API = import.meta.env.VITE_JUDGE_API_URL ?? '/api/judge'

export function fetchVerdicts(limit = 50, simulated?: boolean) {
  const extra = simulated ? '&simulated=true' : ''
  return apiGet<JudgeResult[]>(`${JUDGE_API}/verdicts?limit=${limit}${extra}`, 'Could not load judge verdicts')
}

export function fetchIncidents(status?: Incident['status'], limit = 200) {
  const query = new URLSearchParams({ limit: String(limit), ...(status ? { status } : {}) })
  return apiGet<Incident[]>(`${JUDGE_API}/incidents?${query}`, 'Could not load incidents')
}

export function fetchIncident(id: string) {
  return apiGet<IncidentDetail>(`${JUDGE_API}/incidents/${encodeURIComponent(id)}`, 'Could not load the incident')
}

/** Everything that happened to an incident, oldest first. */
export function fetchActivity(id: string) {
  return apiGet<ActivityEntry[]>(`${JUDGE_API}/incidents/${encodeURIComponent(id)}/activity`, 'Could not load the activity')
}

/** `note`: why it was closed, optional; it goes on the Activity row. */
export function resolveIncident(id: string, note = '') {
  const trimmed = note.trim()
  return apiSend<Incident>('POST', `${JUDGE_API}/incidents/${id}/resolution`, trimmed ? { note: trimmed } : undefined, 'Could not resolve the incident')
}

/** Append a comment (1 to 1000 characters); allowed on resolved incidents too. */
export function addComment(id: string, text: string) {
  return apiSend<ActivityEntry>('POST', `${JUDGE_API}/incidents/${encodeURIComponent(id)}/comments`, { text: text.trim() }, 'Could not add the comment')
}

export function fetchAssignees() {
  return apiGet<Assignee[]>(`${JUDGE_API}/assignees`, 'Could not load who can take the incident')
}

/** Hand the incident to `assigneeId`. The gateway checks they can own it and fills in their name. */
export function assignIncident(id: string, assigneeId: string, reason: string) {
  return apiSend<Incident>('PUT', `${JUDGE_API}/incidents/${id}/assignment`, { assignee_id: assigneeId, note: reason.trim() || null }, 'Could not reassign the incident')
}

export function reopenIncident(id: string, reason: string) {
  return apiSend<Incident>('POST', `${JUDGE_API}/incidents/${id}/reopening`, { reason: reason.trim() }, 'Could not reopen the incident')
}

export function snoozeHost(id: string, hours: number, reason: string) {
  return apiSend<Incident>('PUT', `${JUDGE_API}/incidents/${id}/snooze`, { hours, reason: reason.trim() }, 'Could not snooze the host')
}

export function endSnooze(id: string) {
  return apiSend<Incident>('DELETE', `${JUDGE_API}/incidents/${id}/snooze`, undefined, 'Could not end the snooze')
}

export function fetchVerdict(id: string) {
  return apiGet<JudgeResult>(`${JUDGE_API}/verdicts/${encodeURIComponent(id)}`, 'Could not load the verdict')
}

export function acknowledge(id: string, note: string) {
  return apiSend<JudgeResult>('POST', `${JUDGE_API}/verdicts/${id}/acknowledgement`, { note: note.trim() || null }, 'Could not acknowledge the alert')
}

export function unacknowledge(id: string) {
  return apiSend<JudgeResult>('DELETE', `${JUDGE_API}/verdicts/${id}/acknowledgement`, undefined, 'Could not reopen the alert')
}

export function fetchPolicy() {
  return apiGet<Policy>(`${JUDGE_API}/policy`, 'Could not load the current thresholds')
}

export function fetchPolicyHistory() {
  return apiGet<Policy[]>(`${JUDGE_API}/policy/history?limit=100`, 'Could not load the threshold history')
}

export function savePolicy(change: PolicyDocument & { expected_version: number; reason: string }) {
  return apiSend<Policy>('PUT', `${JUDGE_API}/policy`, change, 'Could not save the thresholds')
}

/** Per-host lines the labels support (read-only; applying one is a `savePolicy`). */
export type PolicySuggestions = { policy_version: number | null; suggestions: HostSuggestion[] }

export function fetchPolicySuggestions() {
  return apiGet<PolicySuggestions>(`${JUDGE_API}/policy/suggestions`, 'Could not load the suggested host lines')
}

/** The period's incidents by peak score and truth class: what any candidate line would cut (alert time, `to` exclusive). */
export function fetchScores(from: string, to: string, source?: JudgeResult['source_service']) {
  const query = new URLSearchParams({ from, to })
  if (source) query.set('source', source)
  return apiGet<ScoreHistogram>(`${JUDGE_API}/analytics/scores?${query}`, 'Could not load the incident scores')
}

/** What a saved version did: the same alerts at both lines, and what followed. */
export function fetchPolicyImpact(version: number) {
  return apiGet<PolicyImpact>(`${JUDGE_API}/policy/${version}/impact`, 'Could not load what that version did')
}

/** The message for a failed `savePolicy`: a 409 names the version someone else saved first. */
export function saveErrorText(cause: unknown): string {
  const newer = cause instanceof ApiError && cause.status === 409 ? (cause.body as { error?: { current?: Policy } })?.error?.current : undefined
  if (newer) {
    return `Version ${newer.version} (threshold ${newer.policy.confirm_threshold}) was saved by ${newer.changed_by_name} while you were editing, so nothing was saved. Check it above, then save again to apply your change.`
  }
  return cause instanceof Error ? cause.message : 'Could not save the thresholds'
}

export function fetchFeedback(verdictId: string) {
  return apiGet<VerdictFeedback>(`${JUDGE_API}/verdicts/${verdictId}/feedback`, 'Could not load feedback')
}

export function submitFeedback(verdictId: string, label: FeedbackLabel, note: string | null, basis: FeedbackBasis = 'operator') {
  return apiSend<FeedbackRecord>('POST', `${JUDGE_API}/verdicts/${verdictId}/feedback`, { label, note, basis }, 'Could not save feedback')
}

/** A resolved, confirmed incident nobody has labelled yet. */
export type QueueRow = {
  incident_id: string
  /** Label through this verdict. */
  lead_verdict_id: string
  host: string
  sources: JudgeResult['source_service'][]
  confirmed_at: string
  resolved_at: string
  peak_score: number
  evidence: Evidence | null
}

export type LabelQueue = { waiting: number; rows: QueueRow[] }

export type LabelSummary = {
  labelled: number
  real: number
  false_alarm: number
  suggested: number
  waiting: number
  host: { host: string; labels: number; needed: number } | null
}

export function fetchLabelQueue(limit = 50) {
  return apiGet<LabelQueue>(`${JUDGE_API}/labels/queue?limit=${limit}`, 'Could not load the incidents that need a label')
}

/** `since` counts only labels changed after that time (the model health counter). */
export function fetchLabelSummary(host?: string, since?: string) {
  const query = new URLSearchParams()
  if (host) query.set('host', host)
  if (since) query.set('since', since)
  const text = query.toString()
  return apiGet<LabelSummary>(`${JUDGE_API}/labels/summary${text ? `?${text}` : ''}`, 'Could not load the label counts')
}

// Daily alert volume and the labelled false-alarm rate (SCRUM-196).
export type AlertDayMetrics = {
  date: string
  alerts: number
  labelled_real: number
  labelled_false: number
  labelled_coverage: number
  false_alarm_rate: number | null
}

export type AlertMetrics = {
  host: string | null
  from_date: string
  to_date: string
  days: AlertDayMetrics[]
}

export function fetchAlertMetrics(host: string | undefined, from: string, to: string) {
  const params = new URLSearchParams({ from, to })
  if (host) params.set('host', host)
  return apiGet<AlertMetrics>(`${JUDGE_API}/metrics/alerts?${params}`, 'Could not load alert metrics')
}

// Breach episodes: a forecast warning and the breach the readings later show, in data time.
export type Episode = {
  id: string
  host: string
  metric: string
  outcome: 'pending' | 'predicted' | 'not_predicted' | 'no_breach'
  horizon_h: number
  threshold: number | null
  predicted_at: string | null
  breach_at: string | null
  last_flagged_at: string | null
  /** breach_at minus predicted_at, in minutes; set only when outcome is predicted. */
  lead_minutes: number | null
  /** The forecasting verdict the warning raised, when it raised one. */
  forecast_verdict_id: string | null
}

export function fetchEpisodes(query: { incident_id?: string; host?: string; metric?: string; limit?: number }) {
  const params = new URLSearchParams(Object.entries(query).map(([key, value]) => [key, String(value)]))
  return apiGet<Episode[]>(`${JUDGE_API}/episodes?${params}`, 'Could not load the forecast record')
}

export function fetchLeadTime() {
  return apiGet<LeadTime>(`${JUDGE_API}/metrics/lead-time`, 'Could not load lead times')
}
