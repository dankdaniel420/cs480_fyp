import assert from 'node:assert/strict'
import { test } from 'node:test'
import { formatRate, ratePath } from './Trend.ts'

test('a rate reads as a percentage, an undefined one as a dash', () => {
  assert.equal(formatRate(0.0512), '5.1%')
  assert.equal(formatRate(1, 0), '100%')
  assert.equal(formatRate(null), '–')
  assert.equal(formatRate(undefined), '–')
})

test('the trend line runs left to right, 1 at the top and 0 at the bottom', () => {
  assert.equal(ratePath([1, 0.5, 0], 100, 50), 'M0.0 0.0 L50.0 25.0 L100.0 50.0')
})

test('a day with no value breaks the line instead of dropping to zero', () => {
  assert.equal(ratePath([0.5, null, 0.5], 100, 10), 'M0.0 5.0 M100.0 5.0')
  assert.equal(ratePath([0.2], 100, 10), 'M0.0 8.0')
  assert.equal(ratePath([], 100, 10), '')
})
