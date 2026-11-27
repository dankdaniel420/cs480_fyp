import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * Default poll interval. The data pipeline's grid is 15 minutes and verdicts
 * arrive in bursts, so a minute is frequent enough to look live without
 * hammering the gateway.
 */
export const POLL_INTERVAL_MS = 60_000

/**
 * Fetch on mount, then re-fetch on an interval. `data` is null until the first
 * response; an error after that keeps the last good data on screen.
 * `updatedAt` is when `data` was last fetched successfully.
 *
 * `key` identifies *what* is being fetched (a host name, say). Change it and
 * the fetch re-runs immediately instead of waiting for the next tick. It is a
 * value rather than the fetcher itself so that a caller's inline arrow can't
 * restart the interval on every render.
 */
export function usePolledData<T>(fetcher: () => Promise<T>, intervalMs: number, key = '') {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  // Held in a ref so a caller's inline fetcher doesn't restart the interval on
  // every render; the effect below re-reads it, so it is never stale.
  const latestFetcher = useRef(fetcher)
  useEffect(() => {
    latestFetcher.current = fetcher
  }, [fetcher])

  const reload = useCallback(async () => {
    try {
      setData(await latestFetcher.current())
      setError(null)
      setUpdatedAt(new Date())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load data')
    }
  }, [])

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- reload() only sets state after its await, which is exactly the external-system sync effects are for
    void reload()
    // 0 fetches once: for data that can no longer change, such as a past window.
    const timer = intervalMs > 0 ? setInterval(() => void reload(), intervalMs) : undefined
    return () => clearInterval(timer)
  }, [reload, intervalMs, key])

  return { data, error, updatedAt, reload }
}
