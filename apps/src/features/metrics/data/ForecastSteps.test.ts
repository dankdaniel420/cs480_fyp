import assert from 'node:assert/strict'
import { test } from 'node:test'
import { visibleSteps } from './ForecastSteps.ts'

const steps = [{ t: 10 }, { t: 20 }, { t: 30 }]

test('by default only the steps after the newest reading are drawn', () => {
  assert.deepEqual(visibleSteps(steps, 20, false), [{ t: 30 }])
})

test('a past forecast keeps every step, so the band sits left of the newest reading', () => {
  assert.deepEqual(visibleSteps(steps, 30, true), steps)
})
