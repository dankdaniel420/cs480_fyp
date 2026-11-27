import assert from 'node:assert/strict'
import { test } from 'node:test'
import { accuracyHeadline, formatPct, offerCauses, ratedText, sortCorrections } from './RcaFeedback.ts'

test('headline and percentages', () => {
  assert.equal(accuracyHeadline(4, 12, 0.75), '75% right · 4 of 12 RCAs rated')
  assert.equal(formatPct(null), '—')
  assert.equal(formatPct(0.5), '50%')
})

test('corrections sort by count, then name', () => {
  const sorted = sortCorrections([
    { said: 'b', was: 'x', count: 1 },
    { said: 'a', was: 'y', count: 3 },
    { said: 'a', was: 'x', count: 1 },
  ])
  assert.deepEqual(sorted.map((c) => `${c.said}${c.was}${c.count}`), ['ay3', 'ax1', 'bx1'])
})

test('the rated cause is not offered', () => {
  assert.deepEqual(offerCauses(['a', 'b', 'c'], 'b'), ['a', 'c'])
})

test('rated text', () => {
  assert.equal(ratedText('right', null), 'Rated right')
  assert.equal(ratedText('wrong', 'Disk I/O'), 'Rated wrong · was Disk I/O')
  assert.equal(ratedText('wrong', null), 'Rated wrong')
})
