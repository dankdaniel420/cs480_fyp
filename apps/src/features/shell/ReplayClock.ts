// Import-free so it runs under node --test.

// The feed replays a recorded export in real time, so its readings carry the
// export's dates while alerts carry today's. A day apart is not an ingestion
// delay, it is a replay, and the header says so.
export const REPLAY_AFTER_MS = 24 * 60 * 60_000

/** "Replay data · newest reading 30 May 2026, 04:45 UTC" when the newest reading is over a day old; otherwise null. */
export function replayLabel(readings: { time: string }[] | null, now: Date, format: (iso: string) => string): string | null {
  if (!readings?.length) return null
  const newest = readings.reduce((max, reading) => (reading.time > max ? reading.time : max), '')
  if (now.getTime() - Date.parse(newest) <= REPLAY_AFTER_MS) return null
  return `Replay data · newest reading ${format(newest)}`
}
