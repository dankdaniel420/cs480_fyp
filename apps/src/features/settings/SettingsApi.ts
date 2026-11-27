import { apiGet, apiSend } from '../../shared/lib/Api'
import { useTimeZoneStore } from '../../shared/lib/UseFormatTime'
import { useAuthStore } from '../auth/AuthStore'
import { type Theme, useThemeStore } from '../theme/ThemeStore'

export type NotificationEvent = 'alert.confirmed' | 'alert.inconclusive' | 'alert.acknowledged' | 'threshold.changed'

export type Profile = {
  username: string
  name: string
  email: string | null
  role: string
  permissions: string[]
  last_sign_in_at: string | null
}

export type NotificationPrefs = {
  events: NotificationEvent[]
  channels: { in_app: boolean; email: boolean }
}

export type Preferences = {
  theme: Theme
  timezone: string | null
  notifications: NotificationPrefs
  allowed_events: NotificationEvent[]
}

export type UserSession = { id: string; user_agent: string | null; ip: string | null; issued_at: string; current: boolean }

export function fetchProfile() {
  return apiGet<Profile>('/me/profile', 'Could not load your profile')
}

export function fetchPreferences() {
  return apiGet<Preferences>('/me/preferences', 'Could not load your preferences')
}

export function updatePreferences(change: { theme?: Theme; timezone?: string | null; notifications?: Partial<NotificationPrefs> }) {
  return apiSend<Preferences>('PATCH', '/me/preferences', change, 'Could not save your preferences')
}

export function fetchSessions() {
  return apiGet<UserSession[]>('/me/sessions', 'Could not load your sessions')
}

export function endSession(id: string) {
  return apiSend<null>('DELETE', `/me/sessions/${id}`, undefined, 'Could not sign out that session')
}

export function signOutEverywhere() {
  return apiSend<null>('POST', '/auth/logout-all', undefined, 'Could not sign out everywhere')
}

export function changePassword(currentPassword: string, newPassword: string) {
  return apiSend<null>('POST', '/auth/password', { current_password: currentPassword, new_password: newPassword }, 'Could not change your password')
}

/** Apply the server's preferences on sign-in: the server wins, and the theme cache follows it. */
export async function loadPreferences() {
  try {
    const preferences = await fetchPreferences()
    useThemeStore.getState().setTheme(preferences.theme)
    useTimeZoneStore.getState().setTimeZone(preferences.timezone)
  } catch {
    // Keep this device's cached theme and zone; the next sign-in tries again.
  }
}

/**
 * Switch at once (optimistic) and save to the account when signed in. On the
 * sign-in page there is no account yet, so only this device's cache changes.
 * A failed save rolls the theme back and rethrows for the caller to show.
 */
export async function saveTheme(theme: Theme) {
  const previous = useThemeStore.getState().theme
  useThemeStore.getState().setTheme(theme)
  if (!useAuthStore.getState().accessToken) return
  try {
    await updatePreferences({ theme })
  } catch (cause) {
    useThemeStore.getState().setTheme(previous)
    throw cause
  }
}
