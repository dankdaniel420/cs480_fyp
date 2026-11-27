// What the forecaster can and cannot see for the two spiky metrics, as static copy. Pure and import-free so node --test
// loads it.
//
// The figures are the output of `python ml/forecasting/backtest_recurrence.py data/raw/telemetry.csv` on the test half
// of the export, rounded to whole numbers: Avg Wait warned of 157 of 928 breaches (16.9%), 60 an hour or more ahead
// (6.5%), 12 of 169 warnings with no breach (7.1%), 621 of 928 breaches (66.9%, "2 in 3") with no reading over the
// line in the 4 h before, warnings from a count of 3; Avg Queue 101 of 207 (48.8%), 48 (23.2%), 31 of 141 (22.0%),
// from a count of 5. Rerun the script and change them here when the table in services/forecasting/forecast.py is
// refitted (planning/hld/wait-queue-forecasting.md, 4.5).

/** One sentence per metric key; Avg_CPU and LoadAvg have none, because their warnings are the forecast's own. */
export const FORECAST_LIMITS: Record<string, string> = {
  'Avg Wait':
    'Average wait: a breach is a single 15-minute spike, and 2 in 3 have no reading over the line in the 4 hours before, so they cannot be warned of. Warnings start once 3 of the last 16 readings are over the line. In the backtest that warned of 17% of wait breaches, 6% an hour or more ahead, and 7% of the warnings had no breach.',
  'Avg Queue':
    'Average queue: breaches come in bursts. Warnings start once 5 of the last 16 readings are over the line. In the backtest that warned of 49% of queue breaches, 23% an hour or more ahead, and 22% of the warnings had no breach.',
}

/** The sentences for the metrics that have a row in the "By metric" table, in table order. */
export const limitsFor = (keys: string[]): string[] => keys.flatMap((key) => (key in FORECAST_LIMITS ? [FORECAST_LIMITS[key]] : []))

/** The third line of the forecasting row of the model table, on the Report and on Model health. */
export const MODEL_LIMIT_LINE = 'Wait and queue are warned of only once spikes repeat; a first spike gives no warning'
