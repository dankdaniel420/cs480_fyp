import assert from 'node:assert/strict'
import { test } from 'node:test'
import { isSnoozed, needsOwner } from './Snooze.ts'

const NOW = Date.parse('2026-11-12T03:00:00Z')
const HOUR = 3_600_000
const until = (offset: number) => ({ until: new Date(NOW + offset).toISOString() })
const incident = { status: 'open', severity: 'confirmed', acknowledgement: null, snooze: null as { until: string } | null | undefined }

test('a snooze counts until its end, and nothing is snoozed without one', () => {
  assert.equal(isSnoozed({ snooze: until(HOUR) }, NOW), true)
  assert.equal(isSnoozed({ snooze: until(0) }, NOW), false)
  assert.equal(isSnoozed({ snooze: until(-HOUR) }, NOW), false)
  assert.equal(isSnoozed({ snooze: null }, NOW), false)
  assert.equal(isSnoozed({}, NOW), false)
})

test('an open, confirmed, unowned incident needs an owner', () => {
  assert.equal(needsOwner(incident, NOW), true)
  assert.equal(needsOwner({ ...incident, snooze: undefined }, NOW), true)
})

test('a snoozed host needs no owner, until the snooze ends', () => {
  assert.equal(needsOwner({ ...incident, snooze: until(HOUR) }, NOW), false)
  assert.equal(needsOwner({ ...incident, snooze: until(HOUR) }, NOW + 2 * HOUR), true)
})

test('an owned, inconclusive or resolved incident never needs an owner', () => {
  assert.equal(needsOwner({ ...incident, acknowledgement: { by_name: 'Olive' } }, NOW), false)
  assert.equal(needsOwner({ ...incident, severity: 'inconclusive' }, NOW), false)
  assert.equal(needsOwner({ ...incident, status: 'resolved' }, NOW), false)
})
