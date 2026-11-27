import assert from 'node:assert/strict'
import { test } from 'node:test'
import { alertsBefore, injectionIdOf, metricRows, scoreSummary, splitWindows } from './BeforeAfter.ts'

const B = '2026-01-01T12:00:00Z'
const t = (min: number) => new Date(Date.parse(B) + min * 60_000).toISOString()
const pt = (min: number, v: Record<string, number>) => ({ _time: t(min), ...v })

test('windows: before excludes the bucket, after includes it and the +2 h edge', () => {
  const items = [-135, -120, -15, 0, 120, 135].map((m) => ({ time: t(m) }))
  const { before, after } = splitWindows(items, (i) => i.time, B)
  assert.deepEqual(before.map((i) => i.time), [t(-120), t(-15)])
  assert.deepEqual(after.map((i) => i.time), [t(0), t(120)])
})

test('metric rows: highlight on a 2-sigma jump, a flat line, or an injected key; none otherwise', () => {
  const points = [-30, -15].map((m, i) => pt(m, { cpu: 10 + i, flat: 5, noisy: 10 + i * 10, gone: 1 })).concat([pt(0, { cpu: 90, flat: 6, noisy: 14 })])
  const rows = Object.fromEntries(metricRows(points, B, ['gone']).map((r) => [r.key, r]))
  assert.equal(rows.cpu.highlighted, true)
  assert.equal(rows.flat.highlighted, true) // std 0, floor still flags a jump
  assert.equal(rows.noisy.highlighted, false)
  assert.equal(rows.gone.highlighted, true) // injected, no reading at the bucket
  assert.equal(rows.gone.after, null)
  assert.equal(rows.cpu.change, 90 - 10.5)
})

test('metric rows: no before window means no jump, only injected keys flag', () => {
  const rows = metricRows([pt(0, { a: 1, b: 2 })], B, ['b'])
  assert.deepEqual(rows.map((r) => [r.key, r.highlighted, r.change]), [['b', true, null], ['a', false, null]])
})

test('score summary: crossing, no score is null not 0', () => {
  const s = (m: number, ratio: number) => ({ time: t(m), ratio, score: ratio, simulated: m === 0 })
  assert.deepEqual(scoreSummary([s(-15, 0.4), s(-30, 0.9), s(0, 3.2)], B), { before: 0.9, after: 3.2, crossed: true })
  assert.deepEqual(scoreSummary([s(-15, 1.5), s(0, 3.2)], B).crossed, false)
  assert.deepEqual(scoreSummary([], B), { before: null, after: null, crossed: false })
})

test('alerts before: same host, within 2 h before the request', () => {
  const a = (host: string, min: number) => ({ host, source_id: 'x', created_at: t(min) })
  const got = alertsBefore('h1', B, [a('h1', -30), a('h1', -130), a('h1', 5), a('h2', -30)])
  assert.deepEqual(got.map((x) => x.created_at), [t(-30)])
})

test('injection id from a source_id', () => {
  assert.equal(injectionIdOf('bucket/inject-abc123.csv:h1'), 'abc123')
  assert.equal(injectionIdOf('bucket/real.csv'), null)
})
