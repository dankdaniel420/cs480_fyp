import { apiGet, apiSend } from '../../shared/lib/Api'

// Root-cause analyses, read through the gateway like the judge. The RCA
// service investigates every confirmed verdict on its own; `alert_id` is the
// verdict's id.
const RCA_API = '/api/rca'

export type LikelyCause = 'cpu_saturation' | 'memory_pressure' | 'disk_io' | 'scheduled_job' | 'application_error' | 'unknown'

export const causeLabels: Record<LikelyCause, string> = {
  cpu_saturation: 'CPU saturation',
  memory_pressure: 'Memory pressure',
  disk_io: 'Disk I/O',
  scheduled_job: 'Scheduled job',
  application_error: 'Application error',
  unknown: 'Cause unclear',
}

export type Evidence = {
  id: string
  type: 'metric' | 'peer_risk' | 'model'
  reference: string
  observed_at: string
  value: string
}

export type Rca = {
  id: string
  alert_id: string
  host: string
  /** A headline, then one "- " line per finding. */
  summary: string
  likely_cause: LikelyCause
  evidence: Evidence[]
  confidence: 'low' | 'medium' | 'high'
  suggested_action: string
  peers_at_risk: string[]
  source: 'llm' | 'template'
  created_at: string
}

// ponytail: the newest 100 cover the judge page's 50 verdicts; a verdict opened
// from an old notification may miss its RCA. Add GET /rca?alert_id= if that matters.
export function fetchRcas(limit = 100) {
  return apiGet<Rca[]>(`${RCA_API}/rca?limit=${limit}`, 'Could not load root-cause analyses')
}

// Operator rating of an RCA: right, or wrong with the cause it really was.
export type RcaRatingValue = 'right' | 'wrong'

export type RcaRatingRecord = {
  rca_id: string
  rating: RcaRatingValue
  correct_cause: LikelyCause | null
  note: string | null
  actor_id: string
  actor_name: string
  revision: number
  created_at: string
  updated_at: string
}

export type RcaRatingBody = { rating: RcaRatingValue; correct_cause?: LikelyCause; note?: string }

export type RcaRatingSummary = {
  total: number
  rated: number
  right: number
  wrong: number
  accuracy: number | null
  by_cause: { cause: LikelyCause; rated: number; right: number; accuracy: number | null }[]
  by_source: { source: Rca['source']; rated: number; right: number; accuracy: number | null }[]
  corrections: { said: LikelyCause; was: LikelyCause; count: number }[]
}

export function fetchRating(rcaId: string) {
  return apiGet<{ rca_id: string; rating: RcaRatingRecord | null }>(`${RCA_API}/rca/${rcaId}/rating`, 'Could not load the rating')
}

export function saveRating(rcaId: string, body: RcaRatingBody) {
  return apiSend<RcaRatingRecord>('PUT', `${RCA_API}/rca/${rcaId}/rating`, body, 'Could not save the rating')
}

export function fetchRatingSummary() {
  return apiGet<RcaRatingSummary>(`${RCA_API}/ratings/summary`, 'Root-cause accuracy unavailable')
}
