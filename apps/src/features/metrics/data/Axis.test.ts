import assert from 'node:assert/strict'
import { test } from 'node:test'
import { niceAxis } from './Axis.ts'

const labels = (low: number, high: number) => {
  const axis = niceAxis(low, high)
  return axis.ticks.map((tick) => tick.toFixed(axis.decimals))
}

test('free memory barely moving still gets distinct labels', () => {
  const axis = niceAxis(12.0, 12.05)
  const shown = labels(12.0, 12.05)
  assert.equal(new Set(shown).size, shown.length)
  assert.ok(axis.ticks.length >= 4 && axis.ticks.length <= 7)
  assert.ok(axis.min <= 12 && axis.max >= 12.05)
})

test('a 0-100 percent series gets round ticks and no decimals', () => {
  const axis = niceAxis(0, 100)
  assert.equal(axis.decimals, 0)
  assert.deepEqual(axis.ticks.slice(0, 6), [0, 20, 40, 60, 80, 100])
  assert.equal(axis.min, 0)
})

test('an all-zero series has a usable axis starting at 0', () => {
  const axis = niceAxis(0, 0)
  assert.equal(axis.min, 0)
  assert.ok(axis.max > 0)
  assert.equal(new Set(labels(0, 0)).size, axis.ticks.length)
})

test('a flat series is not magnified into noise', () => {
  const axis = niceAxis(50, 50)
  assert.ok(axis.max - axis.min >= 50 * 0.02)
  assert.ok(axis.min < 50 && axis.max > 50)
})

test('data that is never negative never gets a negative tick', () => {
  for (const [low, high] of [[0.001, 0.002], [0, 3], [0.5, 0.5], [1, 1.1]]) {
    assert.ok(niceAxis(low, high).ticks.every((tick) => tick >= 0), `${low}..${high}`)
  }
})

test('negative data may go negative', () => {
  assert.ok(niceAxis(-5, -1).min < 0)
})

test('a percentage axis stops at 100', () => {
  const axis = niceAxis(0, 100, 100)
  assert.deepEqual(axis.ticks, [0, 20, 40, 60, 80, 100])
  assert.equal(niceAxis(3.2, 87.9, 100).max, 100)
})
