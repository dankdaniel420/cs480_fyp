import assert from 'node:assert/strict'
import { test } from 'node:test'
import { incidentWindow, latestLabel, metricsView, tooOldMessage } from './IncidentWindow.ts'

test('spans 12 h before the first flag to 4 h after the last, closed once the readings are past it', () => {
  assert.deepEqual(incidentWindow('2026-05-28T22:45:00Z', '2026-05-29T01:00:00Z', '2026-05-30T00:00:00Z'), {
    since: '2026-05-28T10:45:00.000Z',
    until: '2026-05-29T05:00:00.000Z',
    shownUntil: '2026-05-29T05:00:00.000Z',
    open: false,
  })
})

test('a recent incident ends at the newest reading and stays open', () => {
  const window = incidentWindow('2026-05-28T22:45:00Z', '2026-05-28T22:45:00Z', '2026-05-29T00:00:00Z')
  assert.equal(window.until, '2026-05-29T02:45:00.000Z')
  assert.equal(window.shownUntil, '2026-05-29T00:00:00.000Z')
  assert.equal(window.open, true)
})

test('with no newest reading known yet, the window is uncut and closed', () => {
  const window = incidentWindow('2026-05-28T22:45:00Z', '2026-05-28T22:45:00Z', undefined)
  assert.equal(window.shownUntil, window.until)
  assert.equal(window.open, false)
})

test('defaults to the incident time when the flags carry one, and to now when they do not', () => {
  assert.equal(metricsView(null, true), 'incident')
  assert.equal(metricsView('now', true), 'now')
  assert.equal(metricsView(null, false), 'now')
  assert.equal(metricsView('incident', false), 'now')
})

test('a window that ended before the oldest retained reading is too old; otherwise the host was quiet', () => {
  const kept = '2026-05-22T00:00:00Z'
  assert.match(tooOldMessage('2026-05-21T23:00:00Z', kept) ?? '', /no longer kept.*7 days/)
  assert.equal(tooOldMessage('2026-05-22T00:00:00Z', kept), null)
  assert.equal(tooOldMessage('2026-05-25T00:00:00Z', kept), null)
  assert.equal(tooOldMessage('2026-05-01T00:00:00Z', null), null)
  assert.equal(tooOldMessage('2026-05-01T00:00:00Z', undefined), null)
})

test('the corner figure says "Latest" except for a closed past window', () => {
  assert.equal(latestLabel(null), 'Latest')
  assert.equal(latestLabel({ open: true }), 'Latest')
  assert.equal(latestLabel({ open: false }), 'At window end')
})
