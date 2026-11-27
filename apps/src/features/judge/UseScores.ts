import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { rangeOf } from '../reports/Period'
import { fetchScores, type JudgeResult } from './JudgeApi'

export type ScoreSource = 'all' | JudgeResult['source_service']

/** The last 28 days' score histogram (alert time, as the Report's noise section reads it). Asks again only when the source changes. */
export function useScores(source: ScoreSource) {
  return usePolledData(
    () => {
      const window = rangeOf(new Date().toISOString().slice(0, 10), 28)
      return fetchScores(window.from, window.to, source === 'all' ? undefined : source)
    },
    POLL_INTERVAL_MS,
    source,
  )
}
