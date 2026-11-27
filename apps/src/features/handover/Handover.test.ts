import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ackDetail, howResolved, isFresh, labelText, notLabelled, openCounts, orderResolved, resolvedSummary, snapshotLine } from './Handover.ts'

const totals = { confirmed: 7, labelled: 3, acknowledged: 5, median_ack_minutes: 4 as number | null }

test('the four numbers: not labelled yet is confirmed minus labelled and never negative', () => {
  assert.equal(notLabelled(totals), 4)
  assert.equal(notLabelled({ confirmed: 2, labelled: 3 }), 0)
  assert.equal(ackDetail(totals), 'median 4 min')
  assert.equal(ackDetail({ median_ack_minutes: null }), '—')
  assert.equal(ackDetail({ median_ack_minutes: 0 }), 'median 0 min')
  assert.deepEqual(openCounts([{ owner_name: 'Ada' }, { owner_name: null }, { owner_name: null }]), { open: 3, unowned: 2 })
  assert.deepEqual(openCounts([]), { open: 0, unowned: 0 })
})

test('an unlabelled alert is "Not labelled yet", the product\'s one term, and a label is shown as stored', () => {
  assert.equal(labelText(null), 'Not labelled yet')
  assert.equal(labelText('real_incident'), 'Real incident')
  assert.equal(labelText('false_alarm'), 'False alarm')
})

test('how an incident was resolved', () => {
  assert.equal(howResolved({ resolution: 'manual', resolved_by_name: 'Olive' }), 'Resolved by Olive')
  assert.equal(howResolved({ resolution: 'manual', resolved_by_name: null }), 'Resolved by someone')
  assert.equal(howResolved({ resolution: 'quiet', resolved_by_name: null }), 'Went quiet')
})

test('a handover\'s numbers in one line', () => {
  assert.equal(
    snapshotLine({ totals, open: [{ owner_name: null }, { owner_name: 'Ada' }] }),
    '7 confirmed · 5 acknowledged · 2 still open · 4 not labelled yet',
  )
})

test('the Overview links to a handover only while it is under 24 hours old', () => {
  const now = Date.parse('2026-11-12T12:00:00Z')
  const ago = (hours: number) => new Date(now - hours * 3_600_000).toISOString()
  assert.equal(isFresh(ago(0), now), true)
  assert.equal(isFresh(ago(23.99), now), true)
  assert.equal(isFresh(ago(24), now), false)
  assert.equal(isFresh(ago(48), now), false)
})

const row = (id: string, resolution: 'quiet' | 'manual', label: 'real_incident' | 'false_alarm' | null, minutesAgo: number) => ({
  id,
  resolution,
  label,
  resolved_at: new Date(Date.parse('2026-11-12T12:00:00Z') - minutesAgo * 60_000).toISOString(),
})

test('resolved rows: a person\'s or a label first, newest first within each group, input untouched', () => {
  const rows = [row('quiet-new', 'quiet', null, 5), row('manual-old', 'manual', null, 90), row('quiet-labelled', 'quiet', 'false_alarm', 60), row('manual-new', 'manual', 'real_incident', 10)]
  assert.deepEqual(orderResolved(rows).map((r) => r.id), ['manual-new', 'quiet-labelled', 'manual-old', 'quiet-new'])
  assert.equal(rows[0].id, 'quiet-new')
  assert.deepEqual(orderResolved([]), [])
})

test('the one-line summary of what was resolved', () => {
  const rows = [row('a', 'manual', null, 1), row('b', 'quiet', null, 2), row('c', 'quiet', 'false_alarm', 3)]
  assert.equal(resolvedSummary(rows), '3 resolved: 1 by a person, 2 went quiet; 2 not labelled yet')
  assert.equal(resolvedSummary([]), '0 resolved: 0 by a person, 0 went quiet; 0 not labelled yet')
})
