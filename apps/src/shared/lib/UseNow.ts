import { useEffect, useState } from 'react'

/** The current time in ms, refreshed on an interval: for "has this run out yet" checks that must not freeze at first render. */
export function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(timer)
  }, [intervalMs])
  return now
}
