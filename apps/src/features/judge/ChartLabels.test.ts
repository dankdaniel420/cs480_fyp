import assert from 'node:assert/strict'
import { test } from 'node:test'
import { CHAR, type LineLabel, placeLabels, placeValues } from './ChartLabels.ts'

// The histogram's plot runs from x 40 to 624 (score 0 to 1).
const MIN = 40
const MAX = 624
const x = (score: number) => MIN + score * (MAX - MIN)
const put = (confirm: number, candidate: number | null, min = MIN, max = MAX) =>
  placeLabels({ confirm: { x: x(confirm), value: confirm.toFixed(2) }, candidate: candidate === null ? null : { x: x(candidate), value: candidate.toFixed(2) }, min, max })

const inside = (l: LineLabel, min = MIN, max = MAX) => l.left >= min - 1e-9 && l.left + l.width <= max + 1e-9
const touch = (a: LineLabel, b: LineLabel) => a.row === b.row && a.left < b.left + b.width && b.left < a.left + a.width

test('lines far apart share the first row, each beside its own line', () => {
  const [confirm, candidate] = put(0.8, 0.3)
  assert.equal(confirm.text, 'Confirm line 0.80')
  assert.equal(candidate.text, 'Candidate 0.30')
  assert.deepEqual([confirm.row, candidate.row], [0, 0])
  assert.ok(!touch(confirm, candidate))
})

test('lines 0.01 apart never share a row where they would touch', () => {
  for (const [a, b] of [[0.8, 0.81], [0.81, 0.8], [0.5, 0.51], [0.98, 0.99], [0.01, 0.02]] as const) {
    const [confirm, candidate] = put(a, b)
    assert.ok(!touch(confirm, candidate), `${a} and ${b}`)
    assert.ok(inside(confirm) && inside(candidate))
  }
  assert.equal(put(0.5, 0.51)[1].row, 1)
})

test('equal lines get one combined label', () => {
  const labels = put(0.8, 0.8)
  assert.equal(labels.length, 1)
  assert.equal(labels[0].text, 'Confirm and candidate 0.80')
  assert.equal(labels[0].tone, 'both')
  assert.ok(inside(labels[0]))
})

test('no candidate is one confirm label', () => {
  const labels = put(0.8, null)
  assert.deepEqual(labels.map((l) => l.text), ['Confirm line 0.80'])
})

test('labels at each edge stay inside the chart, flipped to the line’s other side', () => {
  for (const [a, b] of [[0.5, null], [1, null], [0.99, 0.99], [0.01, 0.01], [0.01, 0.99], [0.99, 0.01], [0.5, 0.99], [0.99, 0.5]] as const) {
    for (const l of put(a, b)) assert.ok(inside(l), `${a} ${b} ${l.text} ${l.left}`)
  }
  const [edge] = put(0.99, null)
  assert.ok(edge.left + edge.width < x(0.99), 'flipped to the left of its line')
})

test('every pair of lines, at every position, is inside and never touching', () => {
  for (let a = 1; a <= 99; a++) {
    for (let b = 1; b <= 99; b++) {
      const labels = put(a / 100, b / 100)
      assert.ok(labels.length === (a === b ? 1 : 2))
      for (const l of labels) assert.ok(inside(l), `${a} ${b}`)
      if (labels.length === 2) assert.ok(!touch(labels[0], labels[1]), `${a} ${b}`)
    }
  }
})

test('a narrow chart shortens the wording rather than overflowing', () => {
  const narrow = put(0.5, 0.52, 0, 110)
  for (const l of narrow) assert.ok(inside(l, 0, 110), l.text)
  assert.ok(narrow[0].text.length < 'Confirm line 0.50'.length)
  const equal = put(0.5, 0.5, 0, 110)
  assert.ok(inside(equal[0], 0, 110))
  assert.ok(equal[0].width <= 110 && equal[0].width >= '0.50'.length * CHAR - 1e-9)
})

test('a value label that would touch its neighbour is dropped, not drawn over it', () => {
  const kept = placeValues([{ x: 100, y: 60, text: '40' }, { x: 112, y: 60, text: '16' }, { x: 200, y: 60, text: '12' }], 640)
  assert.deepEqual(kept.map((k) => k.text), ['40', '12'])
})

test('value labels at different heights do not clash, and ones off the chart are dropped', () => {
  const kept = placeValues([{ x: 100, y: 60, text: '40' }, { x: 112, y: 100, text: '16' }, { x: 2, y: 60, text: '99' }, { x: 638, y: 60, text: '1,284' }], 640)
  assert.deepEqual(kept.map((k) => k.text), ['40', '16'])
})
