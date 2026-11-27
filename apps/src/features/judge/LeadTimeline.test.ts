import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildTimeline, type TimelineAlert, type TimelineEpisode } from './LeadTimeline.ts'

const episode = (overrides: Partial<TimelineEpisode> = {}): TimelineEpisode => ({
  outcome: 'predicted',
  horizon_h: 4,
  predicted_at: '2026-05-30T12:30:00Z',
  breach_at: '2026-05-30T16:00:00Z',
  lead_minutes: 210,
  forecast_verdict_id: 'fv',
  ...overrides,
})
const detection: TimelineAlert = { id: 'd1', source_service: 'detection', observed_at: '2026-05-30T16:15:00Z' }
const labels = (steps: { label: string }[]) => steps.map((step) => step.label)
const times = (steps: { at: string | null }[]) => steps.map((step) => step.at)

test('predicted: forecast alert, breach, detection alert, and how early it was caught', () => {
  const { steps, chip } = buildTimeline(episode(), [detection], null)
  assert.deepEqual(labels(steps), ['Forecast alert', 'Breach', 'Detection alert'])
  assert.deepEqual(times(steps), ['2026-05-30T12:30:00Z', '2026-05-30T16:00:00Z', '2026-05-30T16:15:00Z'])
  assert.equal(steps[0].verdictId, 'fv')
  assert.equal(steps[2].verdictId, 'd1')
  assert.deepEqual(chip, { text: 'Caught 3 h 30 min early', tone: 'positive' })
})

test('lead times are worded to the minute', () => {
  assert.equal(buildTimeline(episode({ lead_minutes: 45 }), [], null).chip.text, 'Caught 45 min early')
  assert.equal(buildTimeline(episode({ lead_minutes: 120 }), [], null).chip.text, 'Caught 2 h early')
})

test('no detection alert says so and why, and is never "not detected yet"', () => {
  const { steps } = buildTimeline(episode(), [], null)
  assert.equal(steps[2].label, 'No detection alert')
  assert.equal(steps[2].at, null)
  assert.match(steps[2].detail ?? '', /unusual for this host/)
  for (const step of buildTimeline(episode(), [], null).steps) assert.doesNotMatch(step.label, /not detected yet/i)
})

test('the first detection alert by data time counts, not an earlier one with no time or one from another source', () => {
  const alerts: TimelineAlert[] = [
    { id: 'late', source_service: 'detection', observed_at: '2026-05-30T17:00:00Z' },
    { id: 'none', source_service: 'detection', observed_at: null },
    { id: 'early', source_service: 'detection', observed_at: '2026-05-30T16:15:00Z' },
    { id: 'f', source_service: 'forecasting', observed_at: '2026-05-30T12:30:00Z' },
  ]
  assert.equal(buildTimeline(episode(), alerts, null).steps[2].verdictId, 'early')
})

test('a prediction alert is marked the same way when detection never flagged', () => {
  const prediction: TimelineAlert = { id: 'p1', source_service: 'prediction', observed_at: '2026-05-30T16:30:00Z' }
  const step = buildTimeline(episode(), [prediction], null).steps[2]
  assert.deepEqual([step.label, step.at, step.verdictId], ['Prediction alert', '2026-05-30T16:30:00Z', 'p1'])
})

test('not predicted: a breach with no forecast alert before it, with no lead time', () => {
  const { steps, chip } = buildTimeline(episode({ outcome: 'not_predicted', predicted_at: null, lead_minutes: null, forecast_verdict_id: null }), [detection], null)
  assert.deepEqual(labels(steps), ['No forecast alert', 'Breach', 'Detection alert'])
  assert.deepEqual(chip, { text: 'Not predicted', tone: 'warning' })
  const late = buildTimeline(episode({ outcome: 'not_predicted', lead_minutes: null, predicted_at: '2026-05-30T16:00:00Z' }), [], null)
  assert.equal(late.steps[0].label, 'No forecast alert before the breach')
  assert.equal(late.chip.text, 'Not predicted')
})

test('pending: the warning stands and no breach yet, with its age from the newest reading', () => {
  const pending = episode({ outcome: 'pending', breach_at: null, lead_minutes: null })
  const { steps, chip } = buildTimeline(pending, [detection], '2026-05-30T13:45:00Z')
  assert.deepEqual(labels(steps), ['Forecast alert', 'No breach yet'])
  assert.deepEqual(chip, { text: 'Warned 1 h 15 min ago', tone: 'warning' })
  assert.equal(buildTimeline(pending, [], null).chip.text, 'Forecast alert, no breach yet')
  assert.equal(buildTimeline(pending, [], '2026-05-30T12:30:00Z').chip.text, 'Forecast alert, no breach yet')
})

test('no breach: the warning passed with nothing to show for it', () => {
  const { steps, chip } = buildTimeline(episode({ outcome: 'no_breach', breach_at: null, lead_minutes: null }), [], null)
  assert.deepEqual(labels(steps), ['Forecast alert', 'No breach within 4 h'])
  assert.deepEqual(chip, { text: 'Forecast alert, no breach', tone: 'neutral' })
})

test('no episode: not predicted for an alert, not yet for a scenario still running', () => {
  const none = buildTimeline(null, [detection], null)
  assert.deepEqual(labels(none.steps), ['No forecast alert', 'Detection alert'])
  assert.match(none.steps[0].detail ?? '', /before this alert/)
  assert.equal(none.chip.text, 'Not predicted')
  const live = buildTimeline(null, [], null, true)
  assert.deepEqual(labels(live.steps), ['No forecast alert yet'])
  assert.equal(live.chip.text, 'No forecast alert yet')
})
