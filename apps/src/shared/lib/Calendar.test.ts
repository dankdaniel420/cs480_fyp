import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addDays, addMonths, formatRange, isoDate, monthGrid, parseIso } from './Calendar.ts'

test('month grid is 42 days, Monday first, and covers the month', () => {
  const grid = monthGrid(2026, 10) // November 2026 starts on a Sunday
  assert.equal(grid.length, 42)
  assert.equal(isoDate(grid[0]), '2026-10-26')
  assert.equal(grid[0].getDay(), 1)
  assert.ok(grid.some((d) => isoDate(d) === '2026-11-30'))
  assert.equal(isoDate(monthGrid(2026, 5)[0]), '2026-06-01') // June 2026 starts on a Monday
})

test('addDays and addMonths cross boundaries and clamp', () => {
  assert.equal(isoDate(addDays(parseIso('2026-12-31'), 1)), '2027-01-01')
  assert.equal(isoDate(addMonths(parseIso('2026-01-31'), 1)), '2026-02-28')
  assert.equal(isoDate(addMonths(parseIso('2026-01-15'), -1)), '2025-12-15')
})

test('ranges read day-first', () => {
  assert.equal(formatRange(parseIso('2026-11-01'), parseIso('2026-11-08')), '1 – 8 Nov 2026')
  assert.equal(formatRange(parseIso('2026-10-28'), parseIso('2026-11-08')), '28 Oct – 8 Nov 2026')
  assert.equal(formatRange(parseIso('2025-12-28'), parseIso('2026-01-03')), '28 Dec 2025 – 3 Jan 2026')
  assert.equal(formatRange(parseIso('2026-11-08'), parseIso('2026-11-08')), '8 Nov 2026')
})
