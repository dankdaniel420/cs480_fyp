import assert from 'node:assert/strict'
import { test } from 'node:test'
import { basisFor, breachHint, labelEffect, realButtonText, waitingText } from './Queue.ts'

test('the hint says the breach is inferred, and the button says it is confirming', () => {
  assert.equal(breachHint('16:00'), 'Breach followed at 16:00 · inferred')
  assert.equal(realButtonText(true), 'Confirm real incident')
  assert.equal(realButtonText(false), 'Real incident')
})

test('only the pre-filled real incident click is a suggestion; a false alarm never is', () => {
  assert.equal(basisFor('real_incident', true), 'suggested')
  assert.equal(basisFor('real_incident', false), 'operator')
  assert.equal(basisFor('false_alarm', true), 'operator')
  assert.equal(basisFor('false_alarm', false), 'operator')
})

test('what a label does counts towards the labels a host needs', () => {
  assert.equal(
    labelEffect({ host: '4595.ldn.x', labels: 4, needed: 10 }),
    "Counts towards 4595.ldn.x's alarm line (4 of 10 labels needed) and the next retrain check.",
  )
  assert.match(labelEffect({ host: 'a', labels: 12, needed: 10 }) ?? '', /12 labels, enough for a suggestion/)
  assert.equal(labelEffect(null), null)
})

test('the Overview line says nothing when nothing waits', () => {
  assert.equal(waitingText(5), '5 alerts need a label')
  assert.equal(waitingText(1), '1 alert needs a label')
  assert.equal(waitingText(0), null)
})
