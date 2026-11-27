import { useEffect, useState } from 'react'

type Loaded<T> = { key: string; data: T | null; error: string | null }

/**
 * Fetch once when `key` changes, and again only then: the report does not poll. `data` and `error` are both
 * null while the current key loads, so a stale answer for the last period is never shown under the new one.
 */
export function useLoaded<T>(fetcher: () => Promise<T>, key: string): { data: T | null; error: string | null } {
  const [result, setResult] = useState<Loaded<T> | null>(null)
  useEffect(() => {
    let current = true
    fetcher().then(
      (data) => current && setResult({ key, data, error: null }),
      (cause) => current && setResult({ key, data: null, error: cause instanceof Error ? cause.message : 'Could not load' }),
    )
    return () => {
      current = false
    }
    // The fetcher is a new closure every render; `key` says when it would answer differently.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return result?.key === key ? result : { data: null, error: null }
}
