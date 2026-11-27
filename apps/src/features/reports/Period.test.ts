import assert from 'node:assert/strict'
import { test } from 'node:test'
import { clockLabel, periodFromUrl, periodToUrl, rangeLabel, rangeOf, resolvePeriod, sameClock, siteOf } from './Period.ts'

const now = new Date('2026-11-12T09:00:00Z')
const parse = (query: string) => periodFromUrl(new URLSearchParams(query))

test('a period of N days ends on the given day; the API end is exclusive', () => {
  assert.deepEqual(rangeOf('2026-05-30', 7), { from: '2026-05-24', to: '2026-05-31', last: '2026-05-30' })
  assert.deepEqual(rangeOf('2026-03-02', 28), { from: '2026-02-03', to: '2026-03-03', last: '2026-03-02' })
})

test('anything but 28 days is 7, and a bad date or empty site is dropped', () => {
  assert.equal(parse('days=30').days, 7)
  assert.equal(parse('days=28').days, 28)
  assert.deepEqual(parse('alert_to=soon&data_to=2026-13-01&site='), { days: 7, dataTo: null, alertTo: null, site: null })
})

test('the URL round-trips and pins every part', () => {
  const query = 'days=28&data_to=2026-05-30&alert_to=2026-11-12&site=ldn'
  assert.equal(periodToUrl(parse(query)), query)
  assert.equal(periodToUrl(parse('')), 'days=7')
})

test('one clock when the newest reading is recent or unknown, two when it is months old', () => {
  assert.equal(sameClock('2026-11-12T07:00:00Z', now), true)
  assert.equal(sameClock(null, now), true)
  assert.equal(sameClock('2026-05-30T04:45:00Z', now), false)
})

test('in a replay each clock ends on its own day and is labelled', () => {
  const resolved = resolvePeriod(parse(''), '2026-05-30T04:45:00Z', now)

  assert.equal(resolved.replay, true)
  assert.equal(resolved.data.last, '2026-05-30')
  assert.equal(resolved.alert.last, '2026-11-12')
  assert.equal(clockLabel(resolved, 'data'), 'Data time · 24 – 30 May 2026')
  assert.equal(clockLabel(resolved, 'alert'), 'Alert time · 6 – 12 Nov 2026')
})

test('on a live feed both clocks share the dates and nothing is labelled', () => {
  const resolved = resolvePeriod(parse(''), '2026-11-12T07:00:00Z', now)

  assert.deepEqual(resolved.data, resolved.alert)
  assert.equal(clockLabel(resolved, 'alert'), null)
  assert.equal(rangeLabel(resolved.alert), '6 – 12 Nov 2026')
})

test('a pinned link reproduces its period whatever the date today', () => {
  const resolved = resolvePeriod(parse('days=7&data_to=2026-05-29&alert_to=2026-11-06'), '2026-05-30T04:45:00Z', now)

  assert.equal(resolved.data.last, '2026-05-29')
  assert.equal(resolved.alert.last, '2026-11-06')
})

test('the site is the second label of the host', () => {
  assert.deepEqual([siteOf('4595.ldn.domain.net'), siteOf('srv-ldn-014')], ['ldn', 'unknown'])
})
