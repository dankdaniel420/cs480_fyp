import assert from 'node:assert/strict'
import { test } from 'node:test'
import { formatTime, supportedTimeZones } from './Time.ts'

// Run with `npm test` (Node's own runner; no test dependency).

test('one UTC instant reads differently per zone, always with the zone shown', () => {
  const instant = '2026-10-03T06:02:00Z'
  assert.equal(formatTime(instant, 'time', 'Asia/Singapore'), '14:02 GMT+8')
  assert.equal(formatTime(instant, 'time', 'UTC'), '06:02 UTC')
  assert.equal(formatTime(instant, 'datetime', 'America/New_York'), '3 Oct 2026, 02:02 GMT-4')
  assert.equal(formatTime(instant, 'date', 'Pacific/Auckland'), '3 Oct 2026')
})

test('a DST change in Europe/Zurich: the offset and abbreviation move with it', () => {
  // Clocks go forward at 01:00 UTC on 29 March 2026.
  assert.equal(formatTime('2026-03-29T00:30:00Z', 'datetime', 'Europe/Zurich'), '29 Mar 2026, 01:30 CET')
  assert.equal(formatTime('2026-03-29T01:30:00Z', 'datetime', 'Europe/Zurich'), '29 Mar 2026, 03:30 CEST')
})

test('the date can roll over with the zone', () => {
  assert.equal(formatTime('2026-12-31T20:00:00Z', 'date', 'Asia/Tokyo'), '1 Jan 2027')
})

test('Date objects work as well as ISO strings', () => {
  assert.equal(formatTime(new Date('2026-10-03T06:02:00Z'), 'time', 'UTC'), '06:02 UTC')
})

test('the picker offers UTC first and every IANA zone once', () => {
  const zones = supportedTimeZones()
  assert.equal(zones[0], 'UTC')
  assert.ok(zones.includes('Asia/Singapore') && zones.includes('Europe/Zurich'))
  assert.equal(new Set(zones).size, zones.length)
})
