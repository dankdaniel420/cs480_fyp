import { type RawUser, useAuthStore } from '../../features/auth/AuthStore'

// ponytail: one shared refresh promise, no request queue. Concurrent 401s all
// await it and retry once. A queue only pays off if a page fires many calls at once.
// Sharing it also matters for safety: the refresh cookie rotates on use, and
// two refreshes racing with the same cookie look like theft to the gateway.
let refreshing: Promise<boolean> | null = null

async function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = fetch('/auth/refresh', { method: 'POST', credentials: 'include' })
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => {
        if (!body) return false
        useAuthStore.getState().setAccessToken(body.access_token, body.expires_at)
        return true
      })
      .catch(() => false)
      .finally(() => { refreshing = null })
  }
  return refreshing
}

/** On page load: rebuild the in-memory session from the refresh cookie, if there is one. */
export async function restoreSession() {
  const { finishRestoring, setUser } = useAuthStore.getState()
  try {
    if (await refreshSession()) {
      const me = await apiFetch('/auth/me')
      if (me.ok) setUser((await me.json()) as RawUser)
    }
  } catch {
    // No session to restore: the guarded routes send the user to sign in.
  } finally {
    finishRestoring()
  }
}

/** A failed call, with the status and the parsed body (a 409 carries the current state). */
export class ApiError extends Error {
  readonly status: number
  readonly body: unknown

  constructor(message: string, status: number, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

/**
 * Fetch with the access token attached; retries once via a silent refresh on 401.
 * A 403 is "you can't do that", not "you're signed out": it never signs out.
 */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const withAuth = () => {
    const token = useAuthStore.getState().accessToken
    return { ...init, credentials: 'include' as const, headers: { ...init.headers, Authorization: `Bearer ${token}` } }
  }

  let response = await fetch(path, withAuth())
  if (response.status === 401) {
    const refreshed = await refreshSession()
    if (!refreshed) {
      useAuthStore.getState().signOut()
      throw new Error('Session expired')
    }
    response = await fetch(path, withAuth())
  }
  if (response.status === 403) throw new ApiError("You don't have permission to do that.", 403, null)
  return response
}

/**
 * Authenticated GET returning parsed JSON. On failure it prefers the message
 * the service sent — every backend answers with
 * `{"error": {"code", "message", "request_id"}}` — and falls back to
 * `fallbackMessage` when there is nothing readable in the body.
 */
export async function apiGet<T>(path: string, fallbackMessage: string): Promise<T> {
  return parse<T>(await apiFetch(path), fallbackMessage)
}

/** Authenticated write with a JSON body, returning the parsed JSON response. */
export async function apiSend<T>(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', path: string, body: unknown, fallbackMessage: string): Promise<T> {
  const init: RequestInit = { method }
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = JSON.stringify(body)
  }
  return parse<T>(await apiFetch(path, init), fallbackMessage)
}

async function parse<T>(response: Response, fallback: string): Promise<T> {
  // 204 No Content: nothing to parse.
  const body = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) {
    const message = body?.error?.message ?? body?.detail
    throw new ApiError(typeof message === 'string' ? message : fallback, response.status, body)
  }
  return body as T
}
