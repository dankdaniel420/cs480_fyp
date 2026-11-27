import { useCallback } from 'react'
import { create } from 'zustand'
import { browserTimeZone, formatTime, type TimeStyle } from './Time'

/** The signed-in user's chosen zone; null means this device's own. Loaded from /me/preferences. */
export const useTimeZoneStore = create<{ timeZone: string | null; setTimeZone: (timeZone: string | null) => void }>()((set) => ({
  timeZone: null,
  setTimeZone: (timeZone) => set({ timeZone }),
}))

export function useTimeZone(): string {
  return useTimeZoneStore((state) => state.timeZone) ?? browserTimeZone()
}

/** formatTime bound to the user's zone; re-renders the caller when the zone changes. */
export function useFormatTime() {
  const timeZone = useTimeZone()
  return useCallback((when: string | Date, style: TimeStyle = 'datetime') => formatTime(when, style, timeZone), [timeZone])
}
