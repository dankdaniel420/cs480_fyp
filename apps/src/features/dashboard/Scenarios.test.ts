import assert from 'node:assert/strict'
import { test } from 'node:test'
import { alertsFrom, type BreachScenario, countdown, episodeFrom, metricLabel, scenarioChance, shouldAdvance, warmingNote, warmingUp } from './Scenarios.ts'

const scenario = (phase: BreachScenario['phase']): BreachScenario =>
  ({ id: 's', host: 'h1', metric: 'Avg_CPU', onset: '2024-05-01T12:00:00Z', threshold: 90, lead_h: 3, start_at: '2024-05-01T07:00:00Z', phase })
const v = (id: string, observed_at: string | null, host = 'h1') => ({ id, host, observed_at })

test('metric labels', () => {
  assert.equal(metricLabel('Avg_CPU'), 'CPU')
  assert.equal(metricLabel('LoadAvg'), 'Load average')
  assert.equal(metricLabel('Swap'), 'Swap')
})

test('countdown', () => {
  assert.equal(countdown('2024-05-01T12:00:00Z', '2024-05-01T09:45:00Z'), 'breach in 2h 15m of replay time')
  assert.equal(countdown('2024-05-01T12:00:00Z', '2024-05-01T12:00:00Z'), 'breach reached')
  assert.equal(countdown('2024-05-01T12:00:00Z', '2024-05-01T13:00:00Z'), 'breach reached')
  assert.equal(countdown('2024-05-01T12:00:00Z', null), 'replay time unknown')
})

test('alerts count only for the host, in data time at or after the start', () => {
  const list = [v('old', '2024-05-01T06:00:00Z'), v('d1', '2024-05-01T07:00:00Z'), v('d2', '2024-05-01T10:00:00Z'), v('x', '2024-05-01T10:00:00Z', 'h2'), v('none', null)]
  assert.deepEqual(alertsFrom(list, 'h1', '2024-05-01T07:00:00Z').map((item) => item.id), ['d1', 'd2'])
  assert.deepEqual(alertsFrom(list, 'h1', '2024-05-02T00:00:00Z'), [])
})

test('an episode belongs to the scenario only if it began at or after the start', () => {
  const made = (predicted_at: string | null, breach_at: string | null) => ({ predicted_at, breach_at })
  assert.equal(episodeFrom(made('2024-05-01T08:00:00Z', '2024-05-01T12:00:00Z'), '2024-05-01T07:00:00Z')?.predicted_at, '2024-05-01T08:00:00Z')
  assert.equal(episodeFrom(made('2024-04-30T08:00:00Z', '2024-04-30T12:00:00Z'), '2024-05-01T07:00:00Z'), null)
  assert.equal(episodeFrom(made(null, '2024-05-01T12:00:00Z'), '2024-05-01T07:00:00Z')?.breach_at, '2024-05-01T12:00:00Z')
  assert.equal(episodeFrom(null, '2024-05-01T07:00:00Z'), null)
})

test('pacing runs from run-up until an hour past the breach', () => {
  assert.equal(shouldAdvance(null, null), false)
  assert.equal(shouldAdvance(scenario('ahead'), '2024-05-01T05:00:00Z'), true)
  assert.equal(shouldAdvance(scenario('run-up'), '2024-05-01T08:00:00Z'), true)
  assert.equal(shouldAdvance(scenario('breached'), '2024-05-01T12:45:00Z'), true)
  assert.equal(shouldAdvance(scenario('breached'), '2024-05-01T13:00:00Z'), false)
  assert.equal(shouldAdvance(scenario('run-up'), null), true)
})

test('pacing stops once the episode has an outcome, but not while it is only a warning', () => {
  assert.equal(shouldAdvance(scenario('run-up'), '2024-05-01T08:00:00Z', 'pending'), true)
  assert.equal(shouldAdvance(scenario('breached'), '2024-05-01T12:15:00Z', 'predicted'), false)
  assert.equal(shouldAdvance(scenario('breached'), '2024-05-01T12:15:00Z', 'not_predicted'), false)
  assert.equal(shouldAdvance(scenario('run-up'), '2024-05-01T10:00:00Z', 'no_breach'), false)
  assert.equal(shouldAdvance(scenario('run-up'), '2024-05-01T10:00:00Z', null), true)
})

test('a short history says the forecast is warming up', () => {
  assert.equal(warmingUp(36.75), 'Forecast warming up: 37 h of 28 days')
  assert.equal(warmingUp(0), 'Forecast warming up: 0 h of 28 days')
  assert.equal(warmingUp(672), null)
  assert.equal(warmingUp(null), null)
  assert.equal(warmingUp(undefined), null)
})

test('the outlook caveat appears only while the history is short', () => {
  assert.equal(warmingNote(36.75), 'Forecasts are warming up: 37 h of 28 days of history, so early warnings may be missed.')
  assert.equal(warmingNote(672), null)
  assert.equal(warmingNote(null), null)
  assert.equal(warmingNote(undefined), null)
})

test("a scenario shows its own metric's chance, not the host's highest", () => {
  const forecast = {
    horizon_h: 4,
    metrics: [
      { metric: 'Avg Wait', breach: { '1h': 0.4, '4h': 0.79, '12h': 0.95 } },
      { metric: 'Avg_CPU', breach: { '1h': 0.01, '4h': 0.03, '12h': 0.05 } },
      { metric: 'Req/S', breach: null },
    ],
  }
  assert.equal(scenarioChance(forecast, 'Avg_CPU'), 0.03)
  assert.equal(scenarioChance(forecast, 'Req/S'), null)
  assert.equal(scenarioChance(forecast, 'LoadAvg'), null)
})
