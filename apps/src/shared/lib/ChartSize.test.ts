import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chartHeight, evenStep, fitTicks, FALLBACK_WIDTH, usableWidth } from './ChartSize.ts'

test('an unmeasured or collapsed container falls back; a measured one is used whole', () => {
  assert.equal(usableWidth(null), FALLBACK_WIDTH)
  assert.equal(usableWidth(0), FALLBACK_WIDTH)
  assert.equal(usableWidth(1950.6), 1950)
})

test('height grows with width within its limits', () => {
  assert.equal(chartHeight(300, 0.3, 240, 360), 240)
  assert.equal(chartHeight(1000, 0.3, 240, 360), 300)
  assert.equal(chartHeight(1950, 0.3, 240, 360), 360)
})

test('ticks that would touch are dropped in priority order, and ones outside the width too', () => {
  const t = (x: number, text: string, anchor: 'start' | 'middle' | 'end' = 'middle') => ({ x, text, anchor })
  const kept = fitTicks([t(0, '08:00', 'start'), t(300, '20:00', 'end'), t(150, 'now 14:00'), t(280, '19:00')], 300)
  assert.deepEqual(kept.map((k) => k.text), ['08:00', '20:00', 'now 14:00'])
  assert.deepEqual(fitTicks([t(5, 'wide label')], 300), [])
})

test('the even step widens as the pitch narrows', () => {
  assert.equal(evenStep(10, 60, 22), 1)
  assert.equal(evenStep(10, 20, 22), 2)
  assert.equal(evenStep(10, 8, 22), 5)
  assert.equal(evenStep(10, 1, 22), 10)
})
