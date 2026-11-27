import assert from 'node:assert/strict'
import { test } from 'node:test'
import { crossingNote, recurrenceNote, windowLabel } from './ForecastNote.ts'

const T0 = Date.parse('2026-11-12T01:00:00Z')
const at = (i: number) => T0 + (i + 1) * 15 * 60_000
const format = (t: number) => new Date(t).toISOString().slice(11, 16)
// A 12 h forecast (48 steps) at 40, with the listed steps at 90 (the line is 80).
const series = (over: number[]) => Array.from({ length: 48 }, (_, i) => ({ t: at(i), p50: over.includes(i) ? 90 : 40 }))
const note = (steps: ReturnType<typeof series>, sustain = 2, current = 40) =>
  crossingNote({ steps, line: 80, sustain, windowH: 4, now: T0, current, format })

test('a single bucket far out is a brief spike (the 4232.ldn case)', () => {
  assert.equal(note(series([35])), 'Forecast touches the line for 15 min around 10:00: a brief spike, not a sustained breach (30 min or more)')
})

test('a run too short for the sustain length is a spike even inside the window', () => {
  assert.equal(note(series([3, 4]), 3), 'Forecast touches the line for 30 min around 02:00: a brief spike, not a sustained breach (45 min or more)')
})

test('a sustained run after the window says so', () => {
  assert.equal(note(series([35, 36])), 'Forecast crosses the line around 10:00, after the 4 h warning window')
})

test('a sustained run that only completes after the window names the first step outside it', () => {
  assert.equal(note(series([15, 16])), 'Forecast crosses the line around 05:15, after the 4 h warning window')
})

test('a sustained run inside the window is what the chip counts: no note', () => {
  assert.equal(note(series([5, 6])), null)
  assert.equal(note(series([5, 6, 35])), null)
})

test('no crossing, or already over the line, is no note', () => {
  assert.equal(note(series([])), null)
  assert.equal(note(series([35]), 2, 85), null)
})

test('a dip below the line splits a run', () => {
  assert.match(note(series([35, 37]))!, /brief spike/)
})

test('the window label takes the longest wording that fits and clears the others', () => {
  const long = 'Warning window, 4 h'
  assert.deepEqual(windowLabel(100, [long, '4 h window'], 7, 400, []), { text: long, x: 100 })
  assert.deepEqual(windowLabel(100, [long, '4 h window'], 7, 200, []), { text: '4 h window', x: 100 })
  assert.equal(windowLabel(100, [long, '4 h window'], 7, 150, []), null)
  assert.equal(windowLabel(100, [long], 7, 400, [{ left: 150, right: 220 }]), null)
  assert.deepEqual(windowLabel(100, [long], 7, 400, [{ left: 300, right: 350 }]), { text: long, x: 100 })
})

test('a chance from repeating spikes says how many readings are over the line', () => {
  assert.equal(recurrenceNote('recurrence', 3), 'From 3 of the last 16 readings at or over the line. The forecast band does not show these spikes.')
})

test('no recurrence note for the forecast basis, a count of 0, or missing fields', () => {
  assert.equal(recurrenceNote('forecast', 3), null)
  assert.equal(recurrenceNote('recurrence', 0), null)
  assert.equal(recurrenceNote('recurrence', null), null)
  assert.equal(recurrenceNote(undefined, undefined), null)
})
