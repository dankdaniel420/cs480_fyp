import assert from 'node:assert/strict'
import { test } from 'node:test'
import { thresholdChangeText } from './ThresholdChange.ts'

test('lowering confirms more without a person', () => {
  assert.equal(thresholdChangeText(0.8, 0.7), '0.80 → 0.70: more flags will be confirmed without a person.')
})

test('the what-if sentence is repeated after the change', () => {
  const sentence = 'Would miss 1 incident an operator called real. 4 fewer confirmed alerts: 3 labelled false alarms.'
  assert.equal(thresholdChangeText(0.8, 0.95, sentence), `0.80 → 0.95: fewer flags will be confirmed, and more are left for a person. ${sentence}`)
  assert.equal(thresholdChangeText(0.8, 0.7, null), '0.80 → 0.70: more flags will be confirmed without a person.')
})

test('raising leaves more to a person; equal is no change', () => {
  assert.match(thresholdChangeText(0.7, 0.8), /fewer flags will be confirmed/)
  assert.match(thresholdChangeText(0.7, 0.7), /no change/)
})
