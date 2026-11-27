import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type Theme = 'light' | 'dark' | 'system'
type ThemeState = { theme: Theme; setTheme: (theme: Theme) => void }

// The account's theme is the truth (saved via /me/preferences); this
// localStorage copy is the device's cache, so the sign-in page and the first
// paint use the last theme seen here instead of flashing the wrong one.
export const useThemeStore = create<ThemeState>()(persist(
  (set) => ({ theme: 'system', setTheme: (theme) => set({ theme }) }),
  { name: 'ubs-inspired-theme' },
))
