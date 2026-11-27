import assert from 'node:assert/strict'
import { test } from 'node:test'
import { recentOnHost, whyUnsure } from './Inconclusive.ts'

const host = '4595.ldn.domain.net'
const policy = { confirm_threshold: 0.8, host_overrides: { 'other.host': 0.6 } }

test('names the peak against the confirm threshold and the one source that flagged it', () => {
  assert.equal(
    whyUnsure({ host, peak_score: 0.62, sources: ['forecasting'] }, policy),
    'Peak score 0.62, under the 0.80 confirm threshold. Flagged by forecasting only.',
  )
})

test("uses the host's own threshold and lists every source", () => {
  assert.equal(
    whyUnsure({ host: 'other.host', peak_score: 0.55, sources: ['detection', 'prediction', 'forecasting'] }, policy),
    'Peak score 0.55, under the 0.60 confirm threshold. Flagged by detection, prediction and forecasting.',
  )
})

test('a threshold lowered since, or not loaded, is not claimed as the reason', () => {
  assert.equal(
    whyUnsure({ host, peak_score: 0.85, sources: ['detection'] }, policy),
    'Peak score 0.85, judged under an earlier threshold; it is 0.80 now. Flagged by detection only.',
  )
  assert.equal(whyUnsure({ host, peak_score: 0.62, sources: ['forecasting'] }, null), 'Peak score 0.62. Flagged by forecasting only.')
})

test("the host's other incidents, newest first, capped", () => {
  const incidents = ['a', 'b', 'c', 'd', 'e', 'f', 'g'].map((id) => ({ id, host: id === 'b' ? 'other.host' : host }))
  assert.deepEqual(recentOnHost(incidents, { id: 'a', host }, 3).map((entry) => entry.id), ['c', 'd', 'e'])
  assert.deepEqual(recentOnHost(null, { id: 'a', host }), [])
})
