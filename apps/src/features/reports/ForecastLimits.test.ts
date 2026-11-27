import assert from 'node:assert/strict'
import { test } from 'node:test'
import { FORECAST_LIMITS, limitsFor, MODEL_LIMIT_LINE } from './ForecastLimits.ts'

test('the two sentences are exactly the ones in the design', () => {
  assert.equal(
    FORECAST_LIMITS['Avg Wait'],
    'Average wait: a breach is a single 15-minute spike, and 2 in 3 have no reading over the line in the 4 hours before, so they cannot be warned of. Warnings start once 3 of the last 16 readings are over the line. In the backtest that warned of 17% of wait breaches, 6% an hour or more ahead, and 7% of the warnings had no breach.',
  )
  assert.equal(
    FORECAST_LIMITS['Avg Queue'],
    'Average queue: breaches come in bursts. Warnings start once 5 of the last 16 readings are over the line. In the backtest that warned of 49% of queue breaches, 23% an hour or more ahead, and 22% of the warnings had no breach.',
  )
})

test('there is no sentence for the metrics whose warnings are the forecast own', () => {
  assert.deepEqual(Object.keys(FORECAST_LIMITS), ['Avg Wait', 'Avg Queue'])
  assert.deepEqual(limitsFor(['Avg_CPU', 'LoadAvg']), [])
})

test('a sentence appears only for a metric with a row, in table order', () => {
  assert.deepEqual(limitsFor(['Avg Queue', 'Avg_CPU']), [FORECAST_LIMITS['Avg Queue']])
  assert.deepEqual(limitsFor(['Avg Wait', 'Avg Queue']), [FORECAST_LIMITS['Avg Wait'], FORECAST_LIMITS['Avg Queue']])
})

test('the model table line, and no claim that detection covers it', () => {
  assert.equal(MODEL_LIMIT_LINE, 'Wait and queue are warned of only once spikes repeat; a first spike gives no warning')
  const all = [...Object.values(FORECAST_LIMITS), MODEL_LIMIT_LINE].join(' ')
  assert.doesNotMatch(all, /false alarm|false positive|detection covers/i)
})
