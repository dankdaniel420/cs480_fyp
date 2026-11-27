import { create } from 'zustand'

export type Permission =
  | 'monitoring:read'
  | 'alerts:acknowledge'
  | 'alerts:feedback'
  | 'thresholds:write'
  | 'users:manage'
  | 'audit:read'
  | 'models:view'
  | 'models:retrain'

export type User = { id: string; username: string; name: string; role: string; permissions: Permission[]; mustChangePassword: boolean }

export type RawUser = { id: string; username: string; name: string; role: string; permissions: Permission[]; must_change_password: boolean }

type AuthState = {
  accessToken: string | null
  expiresAt: number | null
  user: User | null
  /** True until the first page load has tried to restore a session from the refresh cookie. */
  restoring: boolean
  signIn: (username: string, password: string) => Promise<void>
  signOut: () => void
  setAccessToken: (token: string, expiresAtIso: string) => void
  setUser: (raw: RawUser) => void
  finishRestoring: () => void
}

export function toUser(raw: RawUser): User {
  return { id: raw.id, username: raw.username, name: raw.name, role: raw.role, permissions: raw.permissions, mustChangePassword: raw.must_change_password }
}

// The access token lives in memory only, never in storage XSS could read. A
// reload restores the session from the httpOnly refresh cookie instead (see
// restoreSession in Api.ts). Clear what older builds persisted.
localStorage.removeItem('ubs-inspired-session')

export const useAuthStore = create<AuthState>()((set) => ({
  accessToken: null,
  expiresAt: null,
  user: null,
  restoring: true,
  async signIn(username, password) {
    const res = await fetch('/auth/login', {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    })
    if (!res.ok) {
      const body = await res.json().catch(() => null)
      const detail = body?.detail
      if (res.status === 423 && detail && typeof detail === 'object') {
        throw new Error(`Account locked. Try again in ${Math.ceil(detail.retry_after / 60)} minute(s).`)
      }
      throw new Error(typeof detail === 'string' ? detail : 'Invalid username or password')
    }
    const body = await res.json()
    set({
      accessToken: body.access_token,
      expiresAt: new Date(body.expires_at).getTime(),
      user: toUser(body.user),
    })
  },
  signOut() {
    fetch('/auth/logout', { method: 'POST', credentials: 'include' }).catch(() => {})
    set({ accessToken: null, expiresAt: null, user: null })
  },
  setAccessToken(token, expiresAtIso) {
    set({ accessToken: token, expiresAt: new Date(expiresAtIso).getTime() })
  },
  setUser(raw) {
    set({ user: toUser(raw) })
  },
  finishRestoring() {
    set({ restoring: false })
  },
}))

export function isSessionValid(state: Pick<AuthState, 'accessToken' | 'expiresAt'>) {
  return !!state.accessToken && !!state.expiresAt && Date.now() < state.expiresAt
}

/**
 * Whether the signed-in user holds `permission`. For hiding controls only: the
 * gateway checks every call, so a hidden button is UX, not security.
 */
export function useCan(permission: Permission | undefined) {
  return useAuthStore((state) => !permission || (state.user?.permissions.includes(permission) ?? false))
}
