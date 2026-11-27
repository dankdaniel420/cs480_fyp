import { apiGet, apiSend } from '../../shared/lib/Api'
import type { Verdict } from './PromoteVerdict'

// The monitoring service, read and written through the gateway. It stores every
// prediction the prediction service makes and scores them against the truth
// (the notebook's threshold rules on the clean data), bucket by bucket.
const MONITORING_API = '/api/monitoring'

export const EXPERTS = ['cpu', 'iowait', 'load', 'swap'] as const
export type Expert = (typeof EXPERTS)[number]
export const WINDOWS = ['24h', '7d', '30d'] as const
export type Window = (typeof WINDOWS)[number]

export type Metrics = {
  buckets: number
  tp: number
  fp: number
  fn: number
  tn: number
  /** null when undefined (no flags, or nothing critical), never a made-up 0 or 1. */
  precision: number | null
  recall: number | null
  f1: number | null
  fpr: number | null
}

export type Summary = Metrics & { experts: Record<Expert, Metrics> }

export type Performance = {
  /** The newest clean bucket: the feed is a replay, so windows end here, not at the wall clock. */
  as_of: string | null
  model_version: string
  windows: Record<Window, Summary> | null
  per_host_7d?: Record<string, Metrics>
  daily?: (Metrics & { date: string })[]
  retrain: { recommended: boolean; reasons: string[] }
  targets: { max_fpr: number; min_recall: number }
}

/** Counts of the incidents operators labelled, and how many a model flags (monitoring's label check). */
export type LabelCheckCounts = { real: number; real_flagged: number; false_alarm: number; false_flagged: number }

/** GET /performance/labelled: the serving model, or `available: false` when the judge could not be read. */
export type LabelCheck = ({ available: true; model_version: string; as_of: string; incidents: number; skipped: number } & LabelCheckCounts) | { available: false }

export type Holdout = {
  from: string
  to: string
  hosts: number
  candidate: Summary
  current: Summary & { version: string }
  /** The label check at training time: null when the judge could not be read. Absent on older versions. */
  labelled?: {
    incidents: number
    skipped: number
    real: number
    false_alarm: number
    candidate: { real_flagged: number; false_flagged: number }
    current: { real_flagged: number; false_flagged: number }
  } | null
}

export type ModelVersion = {
  version: string
  status: 'training' | 'candidate' | 'current' | 'retired' | 'failed'
  created_at?: string | null
  trained_from?: string | null
  trained_to?: string | null
  holdout?: Holdout | null
  error?: string | null
  promoted_at?: string | null
  promoted_by?: string | null
  /** The server's gate on a scored version: better, worse or mixed, and why. Absent before a holdout exists. */
  verdict?: Verdict
  reasons?: string[]
  /** Why an admin promoted this version when the gate called it worse. */
  promote_reason?: string | null
}

/** One side of a model's before/after: the pooled scores over its 7 days of data, with bucket counts. */
export type ImpactSide = Summary & { version: string | null; from: string; to: string }

/** GET /models/{version}/impact. `before` and `after` are null until the version has scored a bucket. */
export type ModelImpact = {
  version: string
  previous: string | null
  boundary: string | null
  labelled?: Holdout['labelled']
  before: ImpactSide | null
  after: (ImpactSide & { complete: boolean }) | null
}

export function fetchModelImpact(version: string) {
  return apiGet<ModelImpact>(`${MONITORING_API}/models/${encodeURIComponent(version)}/impact`, 'Could not load what this version did')
}

/** One version's performance; no version means the one prediction serves. */
export function fetchPerformance(version?: string) {
  const query = version ? `?version=${encodeURIComponent(version)}` : ''
  return apiGet<Performance>(`${MONITORING_API}/performance${query}`, 'Could not load model performance')
}

export function fetchLabelCheck() {
  return apiGet<LabelCheck>(`${MONITORING_API}/performance/labelled`, 'Could not load the label check')
}

export function fetchModels() {
  return apiGet<{ current: string; versions: ModelVersion[] }>(`${MONITORING_API}/models`, 'Could not load model versions')
}

export function startRetrain() {
  return apiSend<{ version: string; status: 'training' }>('POST', `${MONITORING_API}/models/retrain`, undefined, 'Could not start a retrain')
}

/** A version the gate calls worse is refused (409, with its reasons) unless `reason` has at least 10 characters. */
export function promoteModel(version: string, reason?: string) {
  return apiSend<ModelVersion>('POST', `${MONITORING_API}/models/${encodeURIComponent(version)}/promote`, reason ? { reason } : undefined, `Could not promote ${version}`)
}
