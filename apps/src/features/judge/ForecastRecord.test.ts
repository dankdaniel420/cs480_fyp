import assert from 'node:assert/strict'
import { test } from 'node:test'
import { forecastRecord } from './ForecastRecord.ts'

const ep = (metric: string, outcome: 'pending' | 'predicted' | 'not_predicted' | 'no_breach') => ({ metric, outcome })

test('alerts are counted per metric, split by what followed them', () => {
  const { rows, total } = forecastRecord([
    ...Array.from({ length: 6 }, () => ep('Avg_CPU', 'no_breach')),
    ep('Avg_CPU', 'predicted'),
    ep('Avg_Queue', 'not_predicted'),
    ep('LoadAvg', 'pending'),
  ])

  assert.deepEqual(rows, [
    { metric: 'Avg_CPU', alerts: 7, breached: 1, noBreach: 6, waiting: 0, missed: 0 },
    { metric: 'Avg_Queue', alerts: 0, breached: 0, noBreach: 0, waiting: 0, missed: 1 },
    { metric: 'LoadAvg', alerts: 1, breached: 0, noBreach: 0, waiting: 1, missed: 0 },
  ])
  assert.deepEqual(total, { metric: 'All metrics', alerts: 8, breached: 1, noBreach: 6, waiting: 1, missed: 1 })
})

test('a breach with no alert is never counted as an alert', () => {
  assert.equal(forecastRecord([ep('Avg_Queue', 'not_predicted')]).total.alerts, 0)
})

test('nothing on record is an empty table', () => {
  assert.deepEqual(forecastRecord([]).rows, [])
})
