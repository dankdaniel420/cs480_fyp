export type MetricKey =
  | 'Avg_CPU'
  | 'LoadAvg'
  | 'memUsedGB'
  | 'memFreeGB'
  | 'memTotalGB'
  | 'memUsedPct'
  | 'BandwPct'
  | 'Avg Queue'
  | 'Avg Wait'
  | 'Req/S'
  | 'Write/S'
  | 'pgSwapOutGB'

export type MetricDefinition = {
  key: MetricKey
  label: string
  unit: string
  description: string
  group: 'Compute' | 'Memory' | 'Storage I/O'
}

export const metricDefinitions: MetricDefinition[] = [
  { key: 'Avg_CPU', label: 'Average CPU', unit: '%', description: 'Average CPU utilization.', group: 'Compute' },
  { key: 'LoadAvg', label: 'Load average', unit: 'load', description: 'CPU and system runnable-queue pressure.', group: 'Compute' },
  { key: 'memUsedGB', label: 'Used memory', unit: 'GB', description: 'Memory currently in use.', group: 'Memory' },
  { key: 'memFreeGB', label: 'Free memory', unit: 'GB', description: 'Memory currently available.', group: 'Memory' },
  { key: 'memTotalGB', label: 'Total memory', unit: 'GB', description: 'Installed physical memory.', group: 'Memory' },
  { key: 'memUsedPct', label: 'Memory utilization', unit: '%', description: 'Used memory as a share of installed memory.', group: 'Memory' },
  { key: 'pgSwapOutGB', label: 'Swapped out since boot', unit: 'GB', description: 'Running total of memory swapped out to disk since the host started, not current use. A steeper line means more swapping now.', group: 'Memory' },
  { key: 'Avg Queue', label: 'Average queue', unit: 'queue depth', description: 'Average disk or I/O queue backlog.', group: 'Storage I/O' },
  { key: 'Avg Wait', label: 'Average wait', unit: 'ms', description: 'Average disk or I/O wait time.', group: 'Storage I/O' },
  { key: 'Req/S', label: 'Requests', unit: 'req/s', description: 'Disk, application, or storage requests per second.', group: 'Storage I/O' },
  { key: 'Write/S', label: 'Write operations', unit: 'ops/s', description: 'Disk or storage write activity per second.', group: 'Storage I/O' },
  { key: 'BandwPct', label: 'Bandwidth utilization', unit: '%', description: 'Disk and storage bandwidth utilization.', group: 'Storage I/O' },
]

/** The element id of a metric's chart, so a summary can link to it: keys like "Req/S" aren't usable as one. */
export const metricAnchor = (key: string) => `metric-${key.replace(/[^A-Za-z0-9]+/g, '-')}`
