import assert from 'node:assert/strict'
import { test } from 'node:test'
import { lineLabelY } from './LineLabels.ts'

const flagged = { left: 400, right: 560, y: 12 }

test('a label sits above its line when nothing is there', () => {
  assert.equal(lineLabelY(100, 400, 560, 0, flagged), 95)
  assert.equal(lineLabelY(100, 400, 560, 0, null), 95)
})

test('it drops below the line when it would run off the top or land on the flagged label', () => {
  assert.equal(lineLabelY(16, 400, 560, 0, null), 30)
  assert.equal(lineLabelY(20, 400, 560, 0, flagged), 34)
})

test('it stays above when the flagged label is somewhere else horizontally', () => {
  assert.equal(lineLabelY(30, 400, 560, 0, { left: 54, right: 200, y: 12 }), 25)
})
