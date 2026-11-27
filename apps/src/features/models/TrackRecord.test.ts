import assert from 'node:assert/strict'
import { test } from 'node:test'
import { MIN_RATED, ratingHeadline, ratingPct, trackRecordSummary } from './TrackRecord.ts'

test('the summary reads the window in plain words', () => {
  assert.equal(
    trackRecordSummary({ tp: 93, fp: 93, fn: 7, tn: 9800, recall: 0.93, fpr: 0.0095 }, 0.05),
    'Catches 93 of every 100 real problems. About 1 in 2 alerts is a false alarm. False-positive rate 0.9% (target ≤ 5%).',
  )
})

test('undefined numbers are left out, not made up', () => {
  assert.equal(trackRecordSummary({ tp: 0, fp: 0, fn: 0, tn: 100, recall: null, fpr: 0 }, 0.05), 'False-positive rate 0.0% (target ≤ 5%).')
  assert.match(trackRecordSummary({ tp: 5, fp: 0, fn: 0, tn: 1, recall: 1, fpr: 0 }, 0.05), /No alerts were false alarms/)
})

test('the sample leads and the percentage waits for enough ratings', () => {
  assert.equal(ratingHeadline(1, 45, 1), '1 of 45 RCAs rated')
  assert.equal(ratingHeadline(MIN_RATED, 45, 0.7), '10 of 45 RCAs rated · 70% right')
  assert.equal(ratingPct(3, 0.66), '—')
  assert.equal(ratingPct(12, 0.5), '50%')
})
