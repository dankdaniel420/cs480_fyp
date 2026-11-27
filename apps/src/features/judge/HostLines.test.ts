import assert from 'node:assert/strict'
import { test } from 'node:test'
import { applyReason, canApply, evidenceText, type HostSuggestion, withOverride, withoutOverride } from './HostLines.ts'

const base: HostSuggestion = {
  host: 'web-1', current_threshold: 0.8, suggested_threshold: 0.9, labels_used: 12, real_incident_labels: 9, false_alarm_labels: 3,
  labelled_alerts_before: 12, labelled_alerts_after: 9, expected_alert_count_change: -3, diagnostic: null,
}

test('merging keeps the other hosts and the input', () => {
  const before = { a: 0.7 }
  assert.deepEqual(withOverride(before, 'b', 0.9), { a: 0.7, b: 0.9 })
  assert.deepEqual(before, { a: 0.7 })
})

test('removing a host leaves the rest', () => {
  assert.deepEqual(withoutOverride({ a: 0.7, b: 0.9 }, 'b'), { a: 0.7 })
})

test('apply reason is the ticket wording', () => assert.equal(applyReason(12), 'operator feedback: 12 labels'))

test('evidence sentence for an applicable suggestion', () => {
  assert.equal(evidenceText(base), '12 labels: 9 real, 3 false alarms · 3 fewer false alarms, no real incident lost')
  assert.ok(canApply(base))
})

test('too few labels says how many are needed', () => {
  const s = { ...base, suggested_threshold: null, labels_used: 4, diagnostic: 'fewer than N labelled verdicts' }
  assert.equal(evidenceText(s), '4 of 10 labels needed')
  assert.ok(!canApply(s))
})

test('a diagnostic suggestion is shown with it and gets no button', () => {
  const s = { ...base, real_incident_labels: 0, false_alarm_labels: 10, labels_used: 10, diagnostic: 'no labelled real incidents; recall preservation is not established' }
  assert.match(evidenceText(s), /no labelled real incidents/)
  assert.ok(!canApply(s))
  const none = { ...base, suggested_threshold: null, diagnostic: 'candidate suppresses no labelled false alarms' }
  assert.match(evidenceText(none), /^12 labels: 9 real, 3 false alarms · candidate suppresses/)
})
