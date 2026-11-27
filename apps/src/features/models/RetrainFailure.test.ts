import assert from 'node:assert/strict'
import { test } from 'node:test'
import { retrainFailureText } from './RetrainFailure.ts'

test('a raw error gets context and the reassurance', () => {
  assert.equal(retrainFailureText('No clean data to train on yet'), 'Retrain failed: No clean data to train on yet. The current model is unchanged.')
})

test('a trailing full stop is not doubled; an empty error still reads', () => {
  assert.equal(retrainFailureText('Out of memory.'), 'Retrain failed: Out of memory. The current model is unchanged.')
  assert.equal(retrainFailureText(' '), 'Retrain failed: no reason was recorded. The current model is unchanged.')
})
