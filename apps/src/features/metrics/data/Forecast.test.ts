import assert from 'node:assert/strict'
import { test } from 'node:test'
import { currentForecast, noForecastReason } from './Forecast.ts'

const host = '4595.ldn.domain.net'
const made = (origin: string, forHost = host) => ({ host: forHost, origin })

test('a forecast from the latest reading, or the one forecasting is still catching up from, is current', () => {
  assert.ok(currentForecast(made('2026-05-30T21:15:00Z'), host, '2026-05-30T21:15:00Z'))
  assert.ok(currentForecast(made('2026-05-30T21:00:00Z'), host, '2026-05-30T21:15:00Z'))
})

test('a forecast from before a catch-up is not drawn over the history that overtook it', () => {
  // The reported glitch: a demo fast-forward put the readings at 21:15 while
  // the newest forecast still started from the 16:00 spike.
  assert.equal(currentForecast(made('2026-05-30T16:00:00Z'), host, '2026-05-30T21:15:00Z'), undefined)
})

test("no forecast, another host's, or no readings: nothing to draw", () => {
  assert.equal(currentForecast(null, host, '2026-05-30T21:15:00Z'), undefined)
  assert.equal(currentForecast(made('2026-05-30T21:15:00Z', 'other.host'), host, '2026-05-30T21:15:00Z'), undefined)
  assert.equal(currentForecast(made('2026-05-30T21:15:00Z'), host, undefined), undefined)
})

const format = (iso: string) => `<${iso}>`

test('a forecast older than the newest reading says so with both times', () => {
  // The tester case: a replay restart left every forecast at 28 May 23:00 while readings ran to 29 May 20:45.
  assert.equal(
    noForecastReason(made('2026-05-28T23:00:00Z'), host, '2026-05-29T20:45:00Z', format),
    'The latest forecast starts at <2026-05-28T23:00:00Z>, before the newest reading (<2026-05-29T20:45:00Z>). Forecasts run each pull and should catch up.',
  )
})

test('a forecast ahead of the readings says that instead', () => {
  assert.equal(
    noForecastReason(made('2026-05-30T21:15:00Z'), host, '2026-05-29T20:45:00Z', format),
    'The latest forecast starts at <2026-05-30T21:15:00Z>, after the newest reading (<2026-05-29T20:45:00Z>).',
  )
})

test('no forecast at all, or no readings, is named as such; a current forecast needs no reason', () => {
  assert.equal(noForecastReason(null, host, '2026-05-30T21:15:00Z', format), 'No forecast for this host yet. Forecasts run each pull.')
  assert.equal(noForecastReason(made('2026-05-30T21:15:00Z', 'other.host'), host, '2026-05-30T21:15:00Z', format), 'No forecast for this host yet. Forecasts run each pull.')
  assert.equal(noForecastReason(made('2026-05-30T21:15:00Z'), host, undefined, format), 'No recent readings to forecast from.')
  assert.equal(noForecastReason(made('2026-05-30T21:00:00Z'), host, '2026-05-30T21:15:00Z', format), null)
})
