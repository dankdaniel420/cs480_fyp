import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chartWindow, markers } from './EpisodeView.ts'

const predicted = {
  outcome: 'predicted' as const, horizon_h: 4, predicted_at: '2026-05-30T12:30:00Z', predicted_chance: 0.74,
  last_flagged_at: '2026-05-30T15:45:00Z', breach_at: '2026-05-30T16:00:00Z',
}
const clock = (at: string) => at.slice(11, 16)

test('a warned breach is drawn from 2 h before the warning to 1 h after the breach', () => {
  assert.deepEqual(chartWindow(predicted), { since: '2026-05-30T10:30:00.000Z', until: '2026-05-30T17:00:00.000Z' })
  assert.deepEqual(markers(predicted, clock), ['Warned 12:30 · 74%', 'Breach 16:00'])
})

test('a missed breach starts from the breach and says no warning', () => {
  const missed = { ...predicted, outcome: 'not_predicted' as const, predicted_at: null, predicted_chance: null, last_flagged_at: null }
  assert.deepEqual(chartWindow(missed), { since: '2026-05-30T14:00:00.000Z', until: '2026-05-30T17:00:00.000Z' })
  assert.deepEqual(markers(missed, clock), ['Breach 16:00 · no warning'])
})

test('a warning with no breach runs to the end of its horizon, plus an hour', () => {
  const nothing = { ...predicted, outcome: 'no_breach' as const, breach_at: null, last_flagged_at: '2026-05-30T13:00:00Z' }
  assert.deepEqual(chartWindow(nothing), { since: '2026-05-30T10:30:00.000Z', until: '2026-05-30T18:00:00.000Z' })
  assert.deepEqual(markers(nothing, clock), ['Warned 12:30 · 74%', 'No breach followed'])
  assert.equal(markers({ ...nothing, outcome: 'pending' }, clock)[1], 'No breach yet')
})
