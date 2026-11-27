import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ageText, candidateLine, confirmSentence, countAxis, groups, impactLines, limitsText, type PolicyImpact, type ScoreBin, type ScoreHistogram, whatIfText, windowText } from './WhatIf.ts'

// Fixture L from the design: ten incidents, the line at 0.80.
const bin = (b: number, real = 0, false_alarm = 0, breach_followed = 0, unknown = 0): ScoreBin => ({ bin: b, real, false_alarm, breach_followed, unknown })
const L: ScoreBin[] = [bin(65, 0, 0, 1), bin(72, 1), bin(74, 0, 0, 0, 1), bin(81, 0, 1), bin(83, 0, 0, 1), bin(85, 0, 1), bin(88, 0, 1), bin(90, 0, 0, 1), bin(92, 1), bin(95, 1)]
const DETECTION: ScoreBin[] = [bin(81, 0, 1), bin(83, 0, 0, 1), bin(92, 1), bin(95, 1)]

test('raising the line to 0.90 says what it would stop confirming', () => {
  assert.equal(whatIfText(L, 0.8, 0.9), '4 fewer confirmed alerts: 3 labelled false alarms, 0 labelled real incidents, 1 where a breach followed (inferred), 0 not labelled yet.')
})

test('lowering the line to 0.70 says what it would add', () => {
  assert.equal(whatIfText(L, 0.8, 0.7), '2 more confirmed alerts: 0 labelled false alarms, 1 labelled real incident, 0 where a breach followed (inferred), 1 not labelled yet.')
})

test('the same line is no change, and a move across empty bins says zero', () => {
  assert.equal(whatIfText(L, 0.8, 0.8), 'No change.')
  assert.equal(whatIfText(L, 0.8, 0.8001), 'No change.')
  assert.equal(whatIfText(L, 0.8, 0.81), '0 fewer confirmed alerts: 0 labelled false alarms, 0 labelled real incidents, 0 where a breach followed (inferred), 0 not labelled yet.')
})

test('one source sees only its own incidents', () => {
  assert.equal(whatIfText(DETECTION, 0.8, 0.9), '2 fewer confirmed alerts: 1 labelled false alarm, 0 labelled real incidents, 1 where a breach followed (inferred), 0 not labelled yet.')
})

test('a candidate that would lose a labelled real incident leads with it', () => {
  assert.match(whatIfText(L, 0.8, 0.93), /^Would miss 1 incident an operator called real\. 6 fewer confirmed alerts: /)
  // 0.92 keeps the incident scored 0.92: the line is at or above, not above.
  assert.doesNotMatch(whatIfText(L, 0.8, 0.92), /Would miss/)
  assert.match(whatIfText([bin(90, 2)], 0.8, 0.95), /^Would miss 2 incidents an operator called real\./)
})

test('lowering never reports a miss', () => {
  assert.doesNotMatch(whatIfText(L, 0.8, 0.5), /Would miss/)
})

test('a boundary score belongs to the bin its hundredths name', () => {
  // A score of exactly 0.80 is in bin 80 and is confirmed at 0.80; at 0.81 it would not be.
  assert.match(whatIfText([bin(80, 1)], 0.8, 0.81), /^Would miss 1 incident an operator called real\. 1 fewer confirmed alert: /)
})

test('only a number between 0 and 1 is a candidate', () => {
  assert.equal(candidateLine('0.9'), 0.9)
  for (const bad of ['', ' ', '0', '1', '1.5', '-0.2', 'abc']) assert.equal(candidateLine(bad), null)
})

test('the confirm repeats the sentence and names a single model', () => {
  const h = { current: 0.8, bins: L } as ScoreHistogram
  assert.equal(confirmSentence(h, 0.9, 'all'), whatIfText(L, 0.8, 0.9))
  assert.match(confirmSentence(h, 0.9, 'detection') ?? '', /^For detection alone: 4 fewer confirmed alerts/)
  assert.equal(confirmSentence(null, 0.9, 'all'), null)
  assert.equal(confirmSentence(h, null, 'all'), null)
})

test('with no labels the window says so, in counts', () => {
  const h = { incidents: 74, unscored: 0, bins: [bin(85, 0, 0, 3), bin(88, 0, 0, 0, 71)] } as ScoreHistogram
  assert.equal(
    windowText(h),
    '74 incidents in the last 28 days: 0 labelled real, 0 labelled false alarm, 3 where a breach followed (inferred), 71 not labelled yet. None is labelled yet, so the bars cannot tell a false alarm from a real incident.',
  )
})

test('with one label the window calls the bars a sketch', () => {
  const h = { incidents: 3, unscored: 0, bins: [bin(85, 1), bin(88, 0, 0, 0, 2)] } as ScoreHistogram
  assert.match(windowText(h), /Only 1 incident is labelled: read the bars as a sketch, not a measure\.$/)
})

test('enough labels and an empty window each get their own wording', () => {
  assert.doesNotMatch(windowText({ incidents: 12, unscored: 0, bins: [bin(85, 6, 6)] } as ScoreHistogram), /sketch|None is labelled/)
  assert.equal(windowText({ incidents: 0, unscored: 0, bins: [] } as unknown as ScoreHistogram), 'No incident has a stored score in the last 28 days.')
})

test('the limits are stated for each source, with hosts left out and unscored incidents', () => {
  assert.match(limitsText(null, 0, 0)[0], /forecasting under 0\.50, detection under its alarm line/)
  assert.match(limitsText('forecasting', 0, 0)[0], /nothing below 0\.50/)
  assert.match(limitsText('detection', 0, 0)[0], /its own alarm line/)
  const all = limitsText(null, 2, 1)
  assert.equal(all.length, 4)
  assert.match(all[2], /2 hosts have their own line and are left out/)
  assert.match(all[3], /1 incident has no stored score/)
  assert.match(limitsText(null, 1, 0)[2], /1 host has its own line and is left out/)
})

test('twenty groups of five bins, empty ones present', () => {
  const g = groups(L)
  assert.equal(g.length, 20)
  assert.equal(g[13].total, 1) // bins 65 to 69
  assert.equal(g[16].total, 2) // 80 to 84: bins 81 and 83
  assert.deepEqual(g[16].counts, { real: 0, false_alarm: 1, breach_followed: 1, unknown: 0 })
  assert.equal(g[0].total, 0)
  assert.equal(g.reduce((sum, x) => sum + x.total, 0), 10)
})

test('the count axis starts at zero and uses whole numbers', () => {
  assert.deepEqual(countAxis(0), { max: 1, ticks: [0, 1] })
  assert.deepEqual(countAxis(3), { max: 3, ticks: [0, 1, 2, 3] })
  assert.deepEqual(countAxis(7), { max: 8, ticks: [0, 2, 4, 6, 8] })
  assert.deepEqual(countAxis(31), { max: 40, ticks: [0, 10, 20, 30, 40] })
})

test('ages read as days and hours', () => {
  assert.equal(ageText(52), '2 d 4 h')
  assert.equal(ageText(6), '6 h')
  assert.equal(ageText(168), '7 d 0 h')
})

const counts = (confirmed: number, real: number, false_alarm: number, breach_followed: number) => ({ confirmed, real, false_alarm, breach_followed })
const impact = (change: Partial<PolicyImpact> = {}): PolicyImpact => ({
  version: 3,
  changed_at: '2026-11-12T09:00:00Z',
  window_hours: 168,
  complete: false,
  followed_hours: 52,
  from: { version: 2, confirm_threshold: 0.8 },
  to: { version: 3, confirm_threshold: 0.9 },
  unscored: 0,
  same_alerts: { before: counts(7, 2, 3, 2), after: counts(3, 2, 0, 1) },
  what_followed: { before: counts(7, 2, 3, 2), after: counts(0, 0, 0, 0) },
  ...change,
})

test('the same alerts read as before and after at each line, in counts', () => {
  const [same] = impactLines(impact())
  assert.equal(same.title, 'Same alerts, both lines (0.80 → 0.90)')
  assert.equal(
    same.text,
    'The 7 d 0 h before the change, judged at each line: 7 confirmed → 3 confirmed · labelled false alarms 3 → 0 · labelled real incidents 2 → 2 · breach followed (inferred) 2 → 1',
  )
})

test('what followed says "so far" while the window is running', () => {
  const [, followed] = impactLines(impact())
  assert.match(followed.text, /After so far \(2 d 4 h\): 0 confirmed/)
  assert.doesNotMatch(impactLines(impact({ complete: true }))[1].text, /so far/)
  assert.doesNotMatch(followed.text, /%/)
})

test('under a day either side reads too soon', () => {
  const lines = impactLines(impact({ window_hours: 6, followed_hours: 3 }))
  assert.equal(lines[0].text, 'Too soon to compare: the earlier version was in force for 6 h.')
  assert.equal(lines[1].text, 'Too soon to compare: the new line has been in force for 3 h.')
  // A long window before and a young change: the first line still reads, the second does not.
  const young = impactLines(impact({ followed_hours: 3 }))
  assert.match(young[0].text, /^The 7 d 0 h before/)
  assert.match(young[1].text, /^Too soon/)
})

test('the seed version has nothing to compare', () => {
  const seed = impactLines(impact({ from: null, same_alerts: null, what_followed: null }))
  assert.deepEqual(seed, [{ title: 'Before and after', text: 'No earlier version to compare.' }])
})

test('alerts with no stored score are named', () => {
  assert.match(impactLines(impact({ unscored: 2 }))[0].text, /\(2 incidents with no stored score left out\)$/)
})
