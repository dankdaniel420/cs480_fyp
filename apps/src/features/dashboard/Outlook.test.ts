import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chanceText, duration, type LeadTime, leadTimeSentence, type OutlookRow, until, warnedText, whenText, whySentence } from './Outlook.ts'

const row = (overrides: Partial<OutlookRow> = {}): OutlookRow => ({
  host: 'a',
  metric: 'Avg_CPU',
  state: 'likely',
  chance: 0.74,
  threshold: 80,
  peak: 100,
  expected_at: '2026-05-30T16:00:00Z',
  expected_basis: 'median',
  breached_since: null,
  origin: '2026-05-30T12:30:00Z',
  episode_id: null,
  warned_at: null,
  incident_id: null,
  simulated: false,
  ...overrides,
})
const clock = (at: string) => at.slice(11, 16)
const NEWEST = '2026-05-30T12:30:00Z'

test('a chance from repeating spikes is worded by the count, not the forecast', () => {
  const counted = row({ metric: 'Avg Wait', basis: 'recurrence', recent_over: 3, threshold: 1.2 })
  assert.equal(whySentence(counted, 'Average wait', 'ms'), 'Average wait over its line of 1.2 ms on 3 of the last 16 readings.')
  // The forecast basis, or fields an older judge does not send, read as before.
  assert.equal(whySentence(row({ basis: 'forecast', recent_over: 3 }), 'Average CPU', '%'), 'Average CPU forecast to peak at 100% against a line of 80%.')
  assert.equal(whySentence(row({ basis: 'recurrence' }), 'Average CPU', '%'), 'Average CPU forecast to peak at 100% against a line of 80%.')
})

test('durations', () => {
  assert.equal(duration(210), '3 h 30 min')
  assert.equal(duration(120), '2 h')
  assert.equal(duration(45), '45 min')
  assert.equal(duration(0), '0 min')
})

test('"in" is measured from the newest reading, and only while ahead of it', () => {
  assert.equal(until('2026-05-30T16:00:00Z', NEWEST), 'in 3 h 30 min')
  assert.equal(until('2026-05-30T12:30:00Z', NEWEST), null)
  assert.equal(until('2026-05-30T12:00:00Z', NEWEST), null)
  assert.equal(until('2026-05-30T16:00:00Z', null), null)
})

test('the three When wordings', () => {
  assert.equal(whenText(row(), NEWEST, 4, clock), 'Around 16:00 · in 3 h 30 min')
  assert.equal(whenText(row({ expected_basis: 'upper', expected_at: '2026-05-30T13:00:00Z' }), NEWEST, 4, clock), 'As early as 13:00 · in 30 min')
  assert.equal(whenText(row({ expected_at: null, expected_basis: null }), NEWEST, 4, clock), 'Within 4 h')
  // A forecast behind the newest reading still names its time, without a countdown.
  assert.equal(whenText(row(), '2026-05-30T17:00:00Z', 4, clock), 'Around 16:00')
})

test('the why sentence', () => {
  assert.equal(whySentence(row(), 'Average CPU', '%'), 'Average CPU forecast to peak at 100% against a line of 80%.')
  assert.equal(whySentence(row({ peak: 41.26, threshold: 20 }), 'Average wait', 'ms'), 'Average wait forecast to peak at 41.3 ms against a line of 20 ms.')
  assert.equal(whySentence(row({ peak: null }), 'Average CPU', '%'), 'Average CPU forecast to reach its line of 80%.')
})

test('chance as a percentage', () => {
  assert.equal(chanceText(0.74), '74%')
  assert.equal(chanceText(0.5), '50%')
  assert.equal(chanceText(1), '100%')
})

test('a row already over its line says since when', () => {
  const breaching = row({ state: 'breaching', breached_since: '2026-05-30T12:00:00Z' })
  assert.equal(whenText(breaching, NEWEST, 4, clock), 'Over the line since 12:00')
})

test('the warning is aged from the newest reading, and only while it is behind it', () => {
  const warned = row({ warned_at: '2026-05-30T11:15:00Z' })
  assert.equal(warnedText(warned, NEWEST), 'Warned 1 h 15 min ago')
  assert.equal(warnedText(warned, null), null)
  assert.equal(warnedText(row(), NEWEST), null)
  assert.equal(warnedText(row({ warned_at: NEWEST }), NEWEST), null)
})

const summary = (overrides: Partial<LeadTime> = {}): LeadTime => ({
  breaches: 3,
  predicted: 2,
  not_predicted: 1,
  predicted_share: 0.667,
  median_lead_minutes: 135,
  no_breach: 1,
  pending: 0,
  ...overrides,
})

test('the footer counts breaches, never a rate', () => {
  assert.equal(leadTimeSentence(summary()), 'Predicted 2 of 3 breaches · median warning 2 h 15 min · 1 warning with no breach')
  assert.equal(leadTimeSentence(summary({ breaches: 1, predicted: 0, not_predicted: 1, median_lead_minutes: null, no_breach: 2 })), 'Predicted 0 of 1 breach · 2 warnings with no breach')
  assert.equal(leadTimeSentence(summary({ no_breach: 0 })), 'Predicted 2 of 3 breaches · median warning 2 h 15 min')
})

test('with no breaches on record there is no rate to quote', () => {
  const none = summary({ breaches: 0, predicted: 0, not_predicted: 0, predicted_share: null, median_lead_minutes: null, no_breach: 3 })
  assert.equal(leadTimeSentence(none), 'No breaches on record yet')
})
