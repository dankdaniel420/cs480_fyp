import assert from 'node:assert/strict'
import { test } from 'node:test'
import { reportCsvFiles } from './Export.ts'
import type { ModelInputs } from './Models.ts'
import type { EpisodeRow, IncidentRow, Outcome, PredictionReport, PredictionTotals, ResponseReport, ResponseTotals } from './ReportTypes.ts'

// The spec's fixture F, alert side.
const totals = (over: Partial<ResponseTotals> = {}): ResponseTotals => ({
  confirmed: 5, unconfirmed: 7, labelled: 3, labelled_real: 2, labelled_false: 1, labelled_share: 0.6, false_alarm_share: 1 / 3,
  acknowledged: 3, median_ack_minutes: 6, closed_unowned: 1, open_unowned: 1, resolved_manual: 2, resolved_quiet: 1, median_resolve_minutes: 40,
  ...over,
})
const empty = totals({ confirmed: 0, unconfirmed: 0, labelled: 0, labelled_real: 0, labelled_false: 0, labelled_share: null, false_alarm_share: null, acknowledged: 0, median_ack_minutes: null, closed_unowned: 0, open_unowned: 0, resolved_manual: 0, resolved_quiet: 0, median_resolve_minutes: null })

const report: ResponseReport = {
  clock: 'alert', from_date: '2026-11-06', to_date: '2026-11-13', site: null, host: null,
  totals: totals(), previous: totals({ confirmed: 4, labelled: 2, labelled_false: 2, median_ack_minutes: 10 }),
  by_source: [], by_site: [], by_host: [],
  weeks: [
    { from_date: '2026-11-06', to_date: '2026-11-13', by_source: [], ...totals() },
    { from_date: '2026-10-30', to_date: '2026-11-06', by_source: [], ...empty },
  ],
}
const row: IncidentRow = {
  id: 'i-1', host: '=cmd|calc', site: 'unknown', status: 'resolved', confirmed_at: '2026-11-12T01:13:00Z', observed_at: null,
  sources: ['detection', 'forecasting'], owner: 'Olive, Ops', ack_minutes: 6, label: 'false_alarm', resolution: 'manual', resolve_minutes: 30,
}

// Data side of fixture F: 3 warned of (210, 60, 30 min), 1 missed, 2 warnings with no breach, 1 still open.
const dataTotals = (over: Partial<PredictionTotals> = {}): PredictionTotals => ({
  breaches: 4, predicted: 3, not_predicted: 1, predicted_share: 0.75, median_lead_minutes: 60, lead_60_plus: 2, lead_minutes_total: 300,
  no_breach: 2, no_breach_share: 0.4, pending: 1, ...over,
})
const dataEmpty = dataTotals({ breaches: 0, predicted: 0, not_predicted: 0, predicted_share: null, median_lead_minutes: null, lead_60_plus: 0, lead_minutes_total: 0, no_breach: 0, no_breach_share: null, pending: 0 })
const prediction: PredictionReport = {
  clock: 'data', from_date: '2026-05-24', to_date: '2026-05-31', site: null, host: null, metric: null,
  totals: dataTotals(), previous: dataTotals({ breaches: 2, predicted: 1, no_breach: 0 }),
  lead_histogram: [], calibration: [], by_metric: [], by_site: [], by_host: [], baseline: { breach_host_days: 3, alert_host_days: 2 }, flagged_by: null,
  weeks: [
    { from_date: '2026-05-24', to_date: '2026-05-31', ...dataTotals() },
    { from_date: '2026-05-17', to_date: '2026-05-24', ...dataEmpty },
  ],
}
const episode = (outcome: Outcome, over: Partial<EpisodeRow> = {}): EpisodeRow => ({
  id: `e-${outcome}`, host: 'a.ldn.x', metric: 'Avg_CPU', outcome, predicted_at: null, predicted_chance: null, breach_at: null, lead_minutes: null, horizon_h: 4, threshold: 80, last_flagged_at: null, ...over,
})
const sevenEpisodes: EpisodeRow[] = [
  episode('predicted', { predicted_at: '2026-05-30T12:30:00Z', predicted_chance: 0.74, breach_at: '2026-05-30T16:00:00Z', lead_minutes: 210 }),
  episode('predicted'), episode('predicted'), episode('not_predicted', { host: '=cmd', breach_at: '2026-05-30T14:00:00Z' }),
  episode('no_breach'), episode('no_breach'), episode('pending'),
]

const models: ModelInputs = {
  forecasting: null,
  flagged: null,
  alerts: [{ key: 'detection', confirmed: 5, labelled: 3, labelled_false: 1, labelled_real: 2, breach_followed: 1, suggested: 0 }],
  prediction: { as_of: '2026-05-30T23:45:00Z', windows: { '7d': { buckets: 100, tp: 93, fp: 93, fn: 7, tn: 9800, recall: 0.93, fpr: 0.0095 } }, targets: { max_fpr: 0.05 } },
  rootCause: { total: 45, rated: 12, right: 9, accuracy: 0.75 },
}

const lines = (content: string) => content.replace('﻿', '').trimEnd().split('\r\n')
const alertOnly = reportCsvFiles({ report, rows: [row], prediction: null, episodes: null }, '2026-11-12', 7)
const files = reportCsvFiles({ report, rows: [row], prediction, episodes: sevenEpisodes }, '2026-11-12', 7)
const named = (set: typeof files, what: string) => lines(set.find((f) => f.name.includes(`-${what}-`))!.content)

test('files are named for the period end and length, the episodes file only with prediction figures', () => {
  assert.deepEqual(files.map((f) => f.name), ['sentinel-summary-2026-11-12-7d.csv', 'sentinel-weekly-2026-11-12-7d.csv', 'sentinel-episodes-2026-11-12-7d.csv', 'sentinel-incidents-2026-11-12-7d.csv'])
  assert.deepEqual(alertOnly.map((f) => f.name), ['sentinel-summary-2026-11-12-7d.csv', 'sentinel-weekly-2026-11-12-7d.csv', 'sentinel-incidents-2026-11-12-7d.csv'])
})

test('the summary has a row per measure, shares as numerator and denominator, each clock with its own dates', () => {
  const rows = named(files, 'summary')
  assert.equal(rows[0], 'measure,clock,from_utc,to_utc,value,previous_value,numerator,denominator')
  assert.equal(rows[1], 'breaches,data,2026-05-24T00:00:00Z,2026-05-31T00:00:00Z,4,2,,')
  assert.ok(rows.includes('breaches_warned_of,data,2026-05-24T00:00:00Z,2026-05-31T00:00:00Z,,1/2,3,4'))
  assert.ok(rows.includes('warnings_with_no_breach,data,2026-05-24T00:00:00Z,2026-05-31T00:00:00Z,,0/1,2,5'))
  assert.ok(rows.includes('confirmed_alerts,alert,2026-11-06T00:00:00Z,2026-11-13T00:00:00Z,5,4,,'))
  assert.ok(rows.includes('false_alarms_of_labelled,alert,2026-11-06T00:00:00Z,2026-11-13T00:00:00Z,,2/2,1,3'))
  assert.ok(rows.includes('median_ack_minutes,alert,2026-11-06T00:00:00Z,2026-11-13T00:00:00Z,6,10,,'))
  assert.equal(rows.length, 1 + 7 + 11)
  assert.equal(named(alertOnly, 'summary').length, 12)
})

test('the weekly file has a column group per clock and leaves an empty week empty, not zero', () => {
  const rows = named(files, 'weekly')
  assert.equal(rows[0], 'data_week_from_utc,data_week_to_utc,breaches,warned_of,median_lead_minutes,alert_week_from_utc,alert_week_to_utc,confirmed_alerts,labelled_alerts,false_alarms,median_ack_minutes')
  assert.equal(rows[1], '2026-05-24T00:00:00Z,2026-05-31T00:00:00Z,4,3,60,2026-11-06T00:00:00Z,2026-11-13T00:00:00Z,5,3,1,6')
  assert.equal(rows[2], '2026-05-17T00:00:00Z,2026-05-24T00:00:00Z,,,,2026-10-30T00:00:00Z,2026-11-06T00:00:00Z,,,,')
  const alone = named(alertOnly, 'weekly')
  assert.equal(alone[0], 'alert_week_from_utc,alert_week_to_utc,confirmed_alerts,labelled_alerts,false_alarms,median_ack_minutes')
  assert.equal(alone[1], '2026-11-06T00:00:00Z,2026-11-13T00:00:00Z,5,3,1,6')
})

test('the episodes file has a row per episode, in data time, and a host that looks like a formula is text', () => {
  const rows = named(files, 'episodes')
  assert.equal(rows.length, 1 + 7)
  assert.equal(rows[0], 'host,site,metric,outcome,predicted_at_utc,predicted_chance,breach_at_utc,lead_minutes,clock')
  assert.equal(rows[1], 'a.ldn.x,ldn,Avg_CPU,predicted,2026-05-30T12:30:00Z,0.74,2026-05-30T16:00:00Z,210,data')
  assert.equal(rows[4], "'=cmd,unknown,Avg_CPU,not_predicted,,,2026-05-30T14:00:00Z,,data")
})

test('the incident file has a row per incident, and a host that looks like a formula is text', () => {
  const rows = named(files, 'incidents')
  assert.equal(rows[0], 'incident_id,host,site,confirmed_at_utc,observed_at_utc,sources,owner,ack_minutes,label,status,resolution,resolve_minutes,clock')
  assert.equal(rows[1], "i-1,'=cmd|calc,unknown,2026-11-12T01:13:00Z,,detection;forecasting,\"Olive, Ops\",6,false_alarm,resolved,manual,30,alert")
})

test('the summary carries the model table figures as numerator and denominator, without a previous period', () => {
  const rows = lines(reportCsvFiles({ report, rows: [row], prediction, episodes: sevenEpisodes, models }, '2026-11-12', 7)[0].content)

  assert.ok(rows.includes('detection_labelled_real,alert,2026-11-06T00:00:00Z,2026-11-13T00:00:00Z,,,2,3'))
  assert.ok(rows.includes('prediction_recall_vs_rule_labels,data,2026-05-23T00:00:00Z,2026-05-30T00:00:00Z,,,93,100'))
  assert.ok(rows.includes('prediction_false_positives_vs_rule_labels,data,2026-05-23T00:00:00Z,2026-05-30T00:00:00Z,,,93,9893'))
  assert.ok(rows.includes('rca_rated_right,alert,,,,,9,12'))
})
