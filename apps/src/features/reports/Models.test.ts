import assert from 'node:assert/strict'
import { test } from 'node:test'
import { hostsAtRisk, labelCheckLine, type ModelInputs, outlookClause, rootCauseLine, scorecardRows, type SourceFigures, trend } from './Models.ts'

const week = { buckets: 2880, tp: 93, fp: 93, fn: 7, tn: 9800, recall: 0.93, fpr: 0.0095 }
const src = (key: SourceFigures['key'], confirmed: number, labelled: number, real: number, followed: number): SourceFigures => ({
  key, confirmed, labelled, labelled_real: real, labelled_false: labelled - real, breach_followed: followed, suggested: 0,
})
// Fixture L (HLD learning-loop 9): detection 3/2/1/1/1, prediction 3/3/1/2/0, forecasting 1/0/0/0/1.
const inputs: ModelInputs = {
  forecasting: { breaches: 5, predicted: 3, median_lead_minutes: 60 },
  flagged: [{ key: 'detection', breaches_flagged: 1 }, { key: 'prediction', breaches_flagged: 1 }],
  alerts: [src('detection', 3, 2, 1, 1), src('prediction', 3, 3, 1, 0), src('forecasting', 1, 0, 0, 1)],
  prediction: { as_of: '2026-05-30T23:45:00Z', windows: { '7d': week }, targets: { max_fpr: 0.05 } },
  rootCause: { total: 45, rated: 1, right: 1, accuracy: 1 },
}
const row = (r: ModelInputs, key: string) => scorecardRows(r).find((x) => x.key === key)!

test('three alerting models, each with the same columns', () => {
  const rows = scorecardRows(inputs)

  assert.deepEqual(rows.map((r) => r.model), ['Forecasting', 'Detection', 'Prediction'])
  assert.ok(rows.every((r) => r.role && r.reading && r.link))
})

test('with fixture L the detection row counts its alerts, labels and the breaches it flagged', () => {
  const detection = row(inputs, 'detection')

  assert.equal(detection.alerts, 3)
  assert.deepEqual(detection.real, { part: 1, whole: 2 })
  assert.deepEqual(detection.falseAlarms, { part: 1, whole: 2 })
  assert.deepEqual(detection.caught, { part: 1, whole: 5 })
  assert.equal(detection.caughtNote, 'Flagged within an hour either side')
})

test('forecasting catches a breach by warning before it, with its median lead', () => {
  const forecasting = row(inputs, 'forecasting')

  assert.deepEqual(forecasting.caught, { part: 3, whole: 5 })
  assert.equal(forecasting.caughtNote, 'Warned a median 1 h ahead')
})

test('no conclusion from fewer than ten labels', () => {
  assert.equal(row(inputs, 'detection').reading, 'Too few labels to judge (2 of 10 needed)')
  assert.equal(row(inputs, 'detection').tone, 'neutral')
})

test('from ten labels the reading says whether the alerts were mostly real or mostly noise', () => {
  const at = (real: number) => ({ ...inputs, alerts: [src('detection', 12, 10, real, 0)] })

  assert.deepEqual([row(at(7), 'detection').reading, row(at(7), 'detection').tone], ['Mostly real alerts', 'positive'])
  assert.deepEqual([row(at(5), 'detection').reading, row(at(5), 'detection').tone], ['Half its labelled alerts were false alarms', 'warning'])
  assert.deepEqual([row(at(3), 'detection').reading, row(at(3), 'detection').tone], ['Noisy: most labelled alerts were false alarms', 'warning'])
})

test('a quiet period says so instead of a conclusion', () => {
  const none = { ...inputs, alerts: [src('detection', 0, 0, 0, 0), src('prediction', 0, 0, 0, 0), src('forecasting', 0, 0, 0, 0)] }

  assert.equal(row(none, 'prediction').reading, 'No alerts in this period')
  assert.equal(row(none, 'prediction').alerts, 0)
})

test('breaches with no verdict time are not known, never zero', () => {
  const detection = row({ ...inputs, flagged: null }, 'detection')

  assert.equal(detection.caught, null)
  assert.equal(detection.caughtNote, 'Not known yet')
})

test('a service that failed blanks only its own cells', () => {
  const noJudge = row({ ...inputs, alerts: null, forecasting: null, flagged: null }, 'detection')

  assert.deepEqual([noJudge.alerts, noJudge.real, noJudge.caught], [null, null, null])
  assert.equal(noJudge.reading, 'Figures unavailable')
  assert.equal(noJudge.caughtNote, 'Breach figures unavailable')
  assert.deepEqual(row({ ...inputs, rootCause: null }, 'detection'), row(inputs, 'detection'))
})

test('root cause is one line: a count below ten ratings, a percentage from ten', () => {
  assert.equal(rootCauseLine(inputs.rootCause), 'Root-cause suggestions: 1 of 45 RCAs rated')
  assert.equal(rootCauseLine({ total: 45, rated: 12, right: 9, accuracy: 0.75 }), 'Root-cause suggestions: 12 of 45 RCAs rated · 75% right')
  assert.equal(rootCauseLine(null), 'Root-cause ratings unavailable')
})

test('the weekly counts come from each week, and an older judge gives none', () => {
  const weeks = [
    { to_date: '2026-11-06', by_source: [src('detection', 2, 1, 1, 0)] },
    { to_date: '2026-11-13', by_source: [src('detection', 3, 2, 1, 1)] },
  ]

  assert.deepEqual(trend(weeks, 'detection'), [
    { to_date: '2026-11-06', confirmed: 2, real: 1, followed: 0 },
    { to_date: '2026-11-13', confirmed: 3, real: 1, followed: 1 },
  ])
  assert.equal(trend([{ to_date: '2026-11-13' }], 'detection'), null)
})

test('the outlook counts hosts once and leaves out simulated ones', () => {
  const rows = [{ host: 'a', simulated: false }, { host: 'a', simulated: false }, { host: 'b', simulated: false }, { host: 'c', simulated: true }]

  assert.equal(hostsAtRisk(rows), 2)
  assert.equal(outlookClause(rows, 4), '2 hosts likely to breach in the next 4 h')
  assert.equal(outlookClause([rows[0]], null), '1 host likely to breach in the next 4 h')
  assert.equal(outlookClause([], 4), null)
})

test('S6: the serving model against labelled incidents, as counts', () => {
  assert.equal(labelCheckLine({ real: 3, real_flagged: 2, false_alarm: 3, false_flagged: 2 }), 'Flagged 2 of 3 incidents operators called real · still flags 2 of 3 they called false alarms')
})

test('S6: no labels says so; one kind of label shows one clause', () => {
  assert.equal(labelCheckLine({ real: 0, real_flagged: 0, false_alarm: 0, false_flagged: 0 }), 'No labelled incidents to check against')
  assert.equal(labelCheckLine({ real: 2, real_flagged: 0, false_alarm: 0, false_flagged: 0 }), 'Flagged 0 of 2 incidents operators called real')
  assert.equal(labelCheckLine({ real: 0, real_flagged: 0, false_alarm: 1, false_flagged: 1 }), 'Flags 1 of 1 they called false alarms')
})

test("with the judge's split, forecasting and prediction each show the breaches they warned of, and how far ahead", () => {
  const split = { ...inputs, warnedBy: [{ key: 'forecasting' as const, breaches_warned: 1, median_lead_minutes: 195 }, { key: 'prediction' as const, breaches_warned: 4, median_lead_minutes: 105 }] }

  assert.deepEqual([row(split, 'forecasting').caught, row(split, 'forecasting').caughtNote], [{ part: 1, whole: 5 }, 'Warned a median 3 h 15 min ahead'])
  assert.deepEqual([row(split, 'prediction').caught, row(split, 'prediction').caughtNote], [{ part: 4, whole: 5 }, 'Warned a median 1 h 45 min ahead'])
  assert.equal(row(split, 'detection').caughtNote, 'Flagged within an hour either side')
})
