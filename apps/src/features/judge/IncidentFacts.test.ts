import assert from 'node:assert/strict'
import { test } from 'node:test'
import { breachedMetrics, flagDetail, lineValue, metricsToCheck } from './IncidentFacts.ts'

test('the metrics that breached, earliest first, one entry per metric with its count', () => {
  const breached = breachedMetrics([
    { metric: 'Avg_CPU', threshold: 80, breach_at: '2026-05-29T02:00:00Z' },
    { metric: 'LoadAvg', threshold: 9.39, breach_at: '2026-05-28T22:45:00Z' },
    { metric: 'Avg_CPU', threshold: 80, breach_at: '2026-05-29T01:00:00Z' },
    { metric: 'Avg_CPU', threshold: 80, breach_at: null },
  ])

  assert.deepEqual(breached, [
    { metric: 'LoadAvg', threshold: 9.39, first: '2026-05-28T22:45:00Z', count: 1 },
    { metric: 'Avg_CPU', threshold: 80, first: '2026-05-29T01:00:00Z', count: 2 },
  ])
})

test('a warning with no breach is not a breached metric', () => {
  assert.deepEqual(breachedMetrics([{ metric: 'Avg_CPU', threshold: 80, breach_at: null }]), [])
})

test("the model's detail is what follows the judge's own sentence", () => {
  assert.equal(
    flagDetail('prediction scored 1.00, at or above the 0.80 confirm threshold. MoE flagged the 2026-05-29 02:45 UTC bucket. Experts that fired: cpu, swap.'),
    'MoE flagged the 2026-05-29 02:45 UTC bucket. Experts that fired: cpu, swap.',
  )
  assert.equal(
    flagDetail('forecasting scored 0.65, below the 0.80 confirm threshold - needs a human look. Chronos-2 forecasts a sustained breach within 4 h: LoadAvg over 9.39 (4h 65%).'),
    'Chronos-2 forecasts a sustained breach within 4 h: LoadAvg over 9.39 (4h 65%).',
  )
  assert.equal(flagDetail('detection scored 0.50, below the 0.80 confirm threshold - needs a human look'), '')
})

test('line values read as people write them', () => {
  assert.deepEqual([lineValue(80), lineValue(9.39), lineValue(2.5), lineValue(1234.6)], ['80', '9.39', '2.5', '1235'])
})

const KEYS = ['Avg_CPU', 'LoadAvg', 'memUsedPct', 'Avg Queue', 'Avg Wait', 'pgSwapOutGB']
const flag = (source_service: string, detail: string) => ({ source_service, reason: `${source_service} scored 0.99, at or above the 0.80 confirm threshold. ${detail}` })

test('what to check: the breached metric first, then what the flags name, the most-named first', () => {
  const leads = metricsToCheck(
    [{ metric: 'LoadAvg', threshold: 9.39, first: '2026-05-29T02:00:00Z', count: 1 }],
    [
      flag('prediction', 'MoE flagged the 2026-05-29 02:00 UTC bucket. Experts that fired: cpu, load.'),
      flag('forecasting', 'Chronos-2 forecasts a sustained breach within 4 h: Avg_CPU over 80 (4h 72%).'),
      flag('detection', 'TranAD\'s anomaly score is 3.0× this host\'s alarm level. Behind it: Avg Wait 40 ms (60% of the score).'),
    ],
    KEYS,
  )

  assert.deepEqual(leads, [
    { metric: 'LoadAvg', breachedAt: '2026-05-29T02:00:00Z', sources: ['prediction'] },
    { metric: 'Avg_CPU', breachedAt: null, sources: ['prediction', 'forecasting'] },
    { metric: 'Avg Wait', breachedAt: null, sources: ['detection'] },
  ])
})

test('the I/O wait expert points at wait and queue; repeats of a source count once', () => {
  const leads = metricsToCheck([], [flag('prediction', 'Experts that fired: iowait.'), flag('prediction', 'Experts that fired: iowait.')], KEYS)
  assert.deepEqual(leads.map((l) => [l.metric, l.sources]), [['Avg Wait', ['prediction']], ['Avg Queue', ['prediction']]])
})

test('nothing named and nothing breached: nothing to point at', () => {
  assert.deepEqual(metricsToCheck([], [flag('detection', '')], KEYS), [])
})
