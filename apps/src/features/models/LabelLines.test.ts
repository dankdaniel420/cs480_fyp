import assert from 'node:assert/strict'
import { test } from 'node:test'
import { holdoutLabelLine, labelCounterLine } from './LabelLines.ts'

const labelled = { real: 3, false_alarm: 3, candidate: { real_flagged: 3, false_flagged: 1 }, current: { real_flagged: 2, false_flagged: 2 } }

test('R2: the candidate against the current model on the labelled incidents', () => {
  assert.equal(
    holdoutLabelLine(labelled),
    'Flags 3 of 3 incidents operators called real (current model: 2 of 3) · still flags 1 of 3 they called false alarms (current: 2 of 3)',
  )
})

test('R2: no labels, an unreadable judge and an old version each say something different', () => {
  assert.equal(holdoutLabelLine({ ...labelled, real: 0, false_alarm: 0 }), 'No labelled incidents to check against')
  assert.equal(holdoutLabelLine(null), 'Labels unavailable')
  assert.equal(holdoutLabelLine(undefined), null)
})

test('R2: one kind of label shows one clause', () => {
  assert.equal(holdoutLabelLine({ ...labelled, false_alarm: 0 }), 'Flags 3 of 3 incidents operators called real (current model: 2 of 3)')
  assert.equal(holdoutLabelLine({ ...labelled, real: 0 }), 'Flags 1 of 3 they called false alarms (current: 2 of 3)')
})

test('R1: new labels since the serving model was trained', () => {
  assert.equal(labelCounterLine({ labelled: 9, real: 6, false_alarm: 3 }, 'moe_20261101T000000Z', '2026-11-01T00:00:00Z'), '9 new labels since moe_20261101T000000Z was trained (6 real, 3 false alarms)')
  assert.equal(labelCounterLine({ labelled: 1, real: 1, false_alarm: 0 }, 'moe_a', '2026-11-01T00:00:00Z'), '1 new label since moe_a was trained (1 real, 0 false alarms)')
  assert.equal(labelCounterLine({ labelled: 0, real: 0, false_alarm: 0 }, 'moe_a', '2026-11-01T00:00:00Z'), 'No new labels since this model was trained.')
})

test('R1: the bundle in the image has no training time, so it counts all labels', () => {
  assert.equal(labelCounterLine({ labelled: 4, real: 3, false_alarm: 1 }, 'moe_w1_005_Standard_prc_p99_min1_v2_joint', null), '4 labels on record')
  assert.equal(labelCounterLine({ labelled: 0, real: 0, false_alarm: 0 }, 'moe_w1_005_Standard_prc_p99_min1_v2_joint', null), 'No labels on record')
})
