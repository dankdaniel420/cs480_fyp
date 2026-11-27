import assert from 'node:assert/strict'
import { test } from 'node:test'
import { type ActivityEntry, type ShownEntry, newestFirst, sentence } from './Activity.ts'

const at = (time: string) => `2026-11-12T${time}:00Z`
const entry = (kind: ShownEntry['kind'], actor: string | null, meta: ShownEntry['meta'] = {}, time = '09:00'): ShownEntry =>
  ({ id: `${kind}-${time}`, kind, at: at(time), actor_name: actor, note: null, meta })
const clock = (when: string) => `T(${when.slice(11, 16)})`

test('every kind reads as one sentence', () => {
  const cases: [ShownEntry, string][] = [
    [entry('opened', null, { source: 'prediction', score: 0.934 }), 'Sentinel opened this: Prediction flagged it at 0.93'],
    [entry('confirmed', null), 'Sentinel confirmed it'],
    [entry('escalated', null, { source: 'detection', score: 0.9 }), 'Sentinel escalated it: Detection scored 0.90'],
    [entry('went_quiet', null), 'Sentinel resolved it after 30 minutes with no flags'],
    [entry('labelled', 'Olive', { label: 'real_incident', basis: 'operator' }), 'Olive labelled it Real incident'],
    [entry('labelled', 'Olive', { label: 'false_alarm', basis: 'operator' }), 'Olive labelled it False alarm'],
    [entry('labelled', 'Olive', { label: 'real_incident', basis: 'suggested' }), 'Olive labelled it Real incident (confirmed the suggestion)'],
    [entry('rated', 'Ada', { rating: 'right' }), 'Ada rated the root cause right'],
    [entry('rated', 'Ada', { rating: 'wrong' }), 'Ada rated the root cause wrong'],
    [entry('acknowledged', 'Olive'), 'Olive acknowledged it'],
    [entry('unacknowledged', 'Olive'), 'Olive un-acknowledged it'],
    [entry('assigned', 'Olive', { assignee_name: 'Ada' }), 'Olive reassigned it to Ada'],
    [entry('assigned', 'Olive', { assignee_name: 'Olive' }), 'Olive took it over'],
    [entry('commented', 'Olive'), 'Olive commented'],
    [entry('resolved', 'Olive'), 'Olive resolved it'],
    [entry('reopened', 'Olive'), 'Olive reopened it'],
    [entry('snoozed', 'Olive', { until: at('13:00') }), 'Olive snoozed this host until T(13:00)'],
    [entry('unsnoozed', 'Olive', { cause: 'manual' }), 'Olive ended the snooze'],
    [entry('unsnoozed', null, { cause: 'confirmed_alert' }), 'Snooze ended: a confirmed alert arrived'],
  ]
  for (const [item, expected] of cases) assert.equal(sentence(item, clock), expected)
})

test('missing meta never prints undefined', () => {
  assert.equal(sentence(entry('opened', null), clock), 'Sentinel opened this: A model flagged it at —')
  assert.equal(sentence(entry('commented', null), clock), 'Someone commented')
})

test('newest first, with the rating merged by time', () => {
  const judge = [entry('opened', null, {}, '09:00'), entry('acknowledged', 'Olive', {}, '09:10'), entry('resolved', 'Olive', {}, '09:30')] as ActivityEntry[]
  const rating = { actor_name: 'Ada', rating: 'right' as const, note: null, updated_at: at('09:20') }
  assert.deepEqual(newestFirst(judge, rating).map((item) => item.kind), ['resolved', 'rated', 'acknowledged', 'opened'])
  assert.deepEqual(newestFirst(judge, null).map((item) => item.kind), ['resolved', 'acknowledged', 'opened'])
})

test("entries at the same instant keep the judge's order, reversed", () => {
  const judge = [entry('opened', null, {}, '09:00'), entry('confirmed', null, {}, '09:00')] as ActivityEntry[]
  assert.deepEqual(newestFirst(judge, null).map((item) => item.kind), ['confirmed', 'opened'])
})
