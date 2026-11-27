import { ShieldOff } from 'lucide-react'
import type { ReactNode } from 'react'
import { useEffect } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { isSessionValid, type Permission, useAuthStore, useCan } from './AuthStore'
import { AppLoading } from '../../shared/ui/AppLoading'

/** Shown in place of a page the signed-in user's role doesn't open. */
export function NoAccess() {
  return (
    <section className="border-t border-rule p-10 text-center" role="alert">
      <ShieldOff aria-hidden="true" className="mx-auto text-ink-subtle" size={20} strokeWidth={1.5} />
      <h1 className="mt-4 font-semibold text-ink">No access</h1>
      <p className="mt-1 text-sm text-ink-muted">Your role doesn't include this page. Ask an admin if you need it.</p>
    </section>
  )
}

type ProtectedRouteProps = {
  children: ReactNode
  /** What the page needs. Without it, any signed-in user may open it. */
  permission?: Permission
  /** Wraps the No access message, so it still shows inside the app shell. */
  frame?: (content: ReactNode) => ReactNode
}

export function ProtectedRoute({ children, permission, frame = (content) => content }: ProtectedRouteProps) {
  // Subscribe to the fields that matter, not the whole store: signing in
  // or changing the theme shouldn't re-render every guarded route.
  const accessToken = useAuthStore((state) => state.accessToken)
  const expiresAt = useAuthStore((state) => state.expiresAt)
  const restoring = useAuthStore((state) => state.restoring)
  const allowed = useCan(permission)
  const location = useLocation()
  const valid = isSessionValid({ accessToken, expiresAt })

  // ponytail: expiry checked on navigation and on any API 401 (see Api.ts), not
  // on a timer -- a user parked on one page keeps stale data until they click.
  useEffect(() => {
    if (!restoring && !valid && accessToken) useAuthStore.getState().signOut()
  }, [restoring, valid, accessToken])

  if (restoring) return <AppLoading />
  if (!valid) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (!allowed) return frame(<NoAccess />)

  return children
}
