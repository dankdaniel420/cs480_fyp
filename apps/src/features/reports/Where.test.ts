import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { PredictionGroup, ResponseGroup } from './ReportTypes.ts'
import { whereRows } from './Where.ts'

const pred = (key: string, breaches: number) => ({ key, breaches }) as PredictionGroup
const resp = (key: string, confirmed: number) => ({ key, confirmed }) as ResponseGroup

test('a name in either report gets a row, most breaches first then most alerts', () => {
  const rows = whereRows([pred('ldn', 2), pred('zur', 1)], [resp('zur', 5), resp('ams', 3), resp('ldn', 1)])

  assert.deepEqual(rows.map((r) => r.key), ['ldn', 'zur', 'ams'])
  assert.equal(rows[2].prediction, null)
  assert.equal(rows[0].response?.confirmed, 1)
})

test('without prediction figures the rows are the alert groups by alerts', () => {
  const rows = whereRows(null, [resp('a', 1), resp('b', 3)])

  assert.deepEqual(rows.map((r) => r.key), ['b', 'a'])
  assert.ok(rows.every((r) => r.prediction === null))
})
