import { metricDefinitions } from '../metrics/data/MetricDefinitions'
import type { Outcome } from './ReportTypes'

export const outcomeLabels: Record<Outcome, string> = {
  predicted: 'Warned and breached',
  not_predicted: 'Breached with no warning',
  no_breach: 'Warned with no breach',
  pending: 'Warning still open',
}

export const metricLabel = (key: string) => metricDefinitions.find((m) => m.key === key)?.label ?? key
