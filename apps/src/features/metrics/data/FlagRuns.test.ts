import assert from 'node:assert/strict'
import { test } from 'node:test'
import { BUCKET_MS, flagLabel, flagRuns } from './FlagRuns.ts'

const at = (hhmm: string) => Date.parse(`2026-05-30T${hhmm}:00Z`)
const format = (t: number) => new Date(t).toISOString().slice(11, 16)

test('two flags ten hours apart are two runs, not one ten-hour block', () => {
  const runs = flagRuns([at('21:00'), Date.parse('2026-05-31T07:00:00Z')])

  assert.equal(runs.length, 2)
  assert.deepEqual(runs.map((r) => r.count), [1, 1])
  assert.equal(flagLabel(runs, format), 'flagged 21:00, 07:00')
})

test('flags in adjacent buckets make one run; the same bucket counts once', () => {
  const runs = flagRuns([at('21:30'), at('21:00'), at('21:15'), at('21:15')])

  assert.deepEqual(runs, [{ start: at('21:00'), end: at('21:30'), count: 3 }])
  assert.equal(flagLabel(runs, format), 'flagged 21:00–21:30')
})

test('a skipped bucket starts a new run', () => {
  const runs = flagRuns([at('21:00'), at('21:00') + 2 * BUCKET_MS])

  assert.equal(runs.length, 2)
})

test('one flag is one time; many runs are counted instead of listed', () => {
  assert.equal(flagLabel(flagRuns([at('09:00')]), format), 'flagged 09:00')
  const many = flagRuns(['01:00', '03:00', '05:00', '05:15', '08:00'].map(at))
  assert.equal(flagLabel(many, format), 'flagged 5 times, 01:00–08:00')
  assert.equal(flagLabel([], format), '')
})
