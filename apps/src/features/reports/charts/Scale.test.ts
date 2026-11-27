import assert from 'node:assert/strict'
import { test } from 'node:test'
import { columnHeights, compactCell, leadColumns, partsText, splitRects, thinLabels, valuesText, weekColumns } from './Scale.ts'

const part = (key: string, count: number, style: 'highlight' | 'bar' | 'hollow' = 'bar') => ({ key, count, style })

test('a bar under the small-sample line is one cell per item, in order', () => {
  const cells = splitRects([part('a', 3, 'highlight'), part('b', 1)], 6, 10)
  assert.deepEqual(cells.map((c) => c.x), [0, 1, 2, 3])
  assert.deepEqual(cells.map((c) => c.style), ['highlight', 'highlight', 'highlight', 'bar'])
  assert.ok(cells.every((c) => c.width === 0.88))
})

test('a big bar is whole parts with a gap before every part but the first', () => {
  const rects = splitRects([part('a', 3, 'highlight'), part('b', 16)], 19, 10)
  assert.equal(rects.length, 2)
  assert.deepEqual(rects[0], { key: 'a', style: 'highlight', x: 0, width: 3 })
  assert.equal(rects[1].x, 3 + 19 / 200)
  assert.ok(Math.abs(rects[1].x + rects[1].width - 19) < 1e-9)
})

test('a part of 0 has no rect, and an empty bar has none at all', () => {
  assert.deepEqual(splitRects([part('a', 0), part('b', 5)], 5, 10).map((r) => r.key), ['b-0', 'b-1', 'b-2', 'b-3', 'b-4'])
  assert.deepEqual(splitRects([part('a', 0), part('b', 20)], 20, 10).map((r) => r.key), ['b'])
  assert.deepEqual(splitRects([part('a', 0), part('b', 0)], 4, 10), [])
})

test('a small bar on a scale over 40 is drawn whole, so a cell is never thinner than its gap', () => {
  const rects = splitRects([part('a', 4, 'highlight'), part('b', 5)], 41, 10)
  assert.deepEqual(rects.map((r) => r.key), ['a', 'b'])
  assert.equal(rects[0].width, 4)
})

test('a bar of exactly the small-sample size is whole, as share() stops writing counts there', () => {
  assert.equal(splitRects([part('a', 4), part('b', 6)], 10, 10).length, 2)
})

test('hollow parts keep their style in cells and in whole parts', () => {
  assert.equal(splitRects([part('a', 1), part('o', 2, 'hollow')], 3, 10)[2].style, 'hollow')
  assert.equal(splitRects([part('a', 20), part('o', 30, 'hollow')], 50, 10)[1].style, 'hollow')
})

test('columnHeights scales to the tallest, keeps null and 0, and never has a max under 1', () => {
  assert.deepEqual(columnHeights([5, null, 0, 10]), { max: 10, heights: [0.5, null, 0, 1] })
  assert.equal(columnHeights([0, 0]).max, 1)
  assert.equal(columnHeights([]).max, 1)
})

test('weekColumns labels the last day of each block and marks the period', () => {
  const weeks = Array.from({ length: 8 }, (_, i) => ({ to_date: i === 7 ? '2026-05-31' : `2026-05-${String(10 + i).padStart(2, '0')}`, n: i }))
  const seven = weekColumns(weeks, 7, (w) => (w.n === 0 ? null : { value: w.n }))
  assert.equal(seven[7].label, '30 May')
  assert.deepEqual(seven.map((c) => c.strong), [false, false, false, false, false, false, false, true])
  assert.equal(weekColumns(weeks, 28, (w) => ({ value: w.n })).filter((c) => c.strong).length, 4)
  assert.equal(seven[0].value, null)
  assert.equal(seven[1].value, 1)
})

test('weekColumns carries the highlighted part only when the pick has one', () => {
  const [a, b] = weekColumns([{ to_date: '2026-03-01' }, { to_date: '2026-03-08' }], 7, (w) => (w.to_date === '2026-03-01' ? { value: 4, highlighted: 1 } : { value: 2 }))
  assert.equal(a.highlighted, 1)
  assert.equal('highlighted' in b, false)
  assert.equal(a.label, '28 Feb')
})

test('valuesText says no data for a null week and keeps a zero', () => {
  assert.equal(valuesText([5, null, 0]), '5, no data, 0')
})

test('leadColumns puts No warning first, apart and plain, then the five bins highlighted', () => {
  const histogram = [{ bin: '<1h', count: 1 }, { bin: '1-2h', count: 1 }, { bin: '2-3h', count: 0 }, { bin: '3-4h', count: 1 }, { bin: '4h+', count: 0 }]
  const columns = leadColumns(histogram, 1)
  assert.deepEqual(columns.map((c) => c.value), [1, 1, 1, 0, 1, 0])
  assert.deepEqual(columns.map((c) => c.label), ['No warning', 'Under 1 h', '1–2 h', '2–3 h', '3–4 h', '4 h or more'])
  assert.equal(columns[0].gapAfter, true)
  assert.equal('highlighted' in columns[0], false)
  assert.ok(columns.slice(1).every((c) => c.highlighted === c.value && !c.gapAfter))
})

test('partsText lower-cases each label and puts the count after it', () => {
  assert.equal(partsText([{ label: 'Warned of beforehand', count: 3 }, { label: 'No warning', count: 1 }]), 'warned of beforehand 3, no warning 1')
})

const dates = ['10 Apr', '17 Apr', '24 Apr', '1 May', '8 May', '15 May', '22 May', '29 May']

test('thinLabels keeps every label when the columns are wide enough, with the month where it changes', () => {
  const all = thinLabels(dates, 40)
  assert.ok(all.every((l) => l !== null))
  assert.deepEqual(all.map((l) => l?.month ?? null), ['Apr', null, null, 'May', null, null, null, null])
})

test('thinLabels drops labels from the oldest end so the newest is always there', () => {
  const half = thinLabels(dates, 15)
  assert.deepEqual(half.map((l) => l?.day ?? null), [null, '17', null, '1', null, '15', null, '29'])
  assert.equal(half[7]?.day, '29')
  const third = thinLabels(dates, 9)
  assert.deepEqual(third.map((l) => l?.day ?? null), [null, '17', null, null, '8', null, null, '29'])
})

test('thinLabels writes the month on the first label that is kept, even when it is not the first column', () => {
  assert.equal(thinLabels(dates, 15)[1]?.month, 'Apr')
})

test('compactCell stacks "1 of 3" only in narrow columns', () => {
  assert.equal(compactCell('1 of 3', 20), '1\nof 3')
  assert.equal(compactCell('1 of 3', 40), '1 of 3')
  assert.equal(compactCell('—', 20), '—')
})
