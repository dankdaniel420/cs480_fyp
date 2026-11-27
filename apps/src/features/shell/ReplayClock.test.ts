import assert from 'node:assert/strict'
import { test } from 'node:test'
import { replayLabel } from './ReplayClock.ts'

const now = new Date('2026-11-12T09:00:00Z')
const format = (iso: string) => `<${iso}>`

test('names the replay and its newest reading when the data is days behind the clock', () => {
  const readings = [{ time: '2026-05-30T04:30:00Z' }, { time: '2026-05-30T04:45:00Z' }, { time: '2026-05-29T20:45:00Z' }]
  assert.equal(replayLabel(readings, now, format), 'Replay data · newest reading <2026-05-30T04:45:00Z>')
})

test('a live feed, or one a few hours late, shows nothing', () => {
  assert.equal(replayLabel([{ time: '2026-11-12T08:45:00Z' }], now, format), null)
  assert.equal(replayLabel([{ time: '2026-11-11T10:00:00Z' }], now, format), null)
})

test('no readings yet: nothing to say', () => {
  assert.equal(replayLabel(null, now, format), null)
  assert.equal(replayLabel([], now, format), null)
})
