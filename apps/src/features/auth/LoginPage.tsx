import { LockKeyhole } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { Button } from '../../shared/ui/Button'
import { ThemeMenu } from '../theme/ThemeMenu'
import { isSessionValid, useAuthStore } from './AuthStore'
import { AppLoading } from '../../shared/ui/AppLoading'

export function LoginPage() {
  const valid = useAuthStore(isSessionValid)
  const restoring = useAuthStore((state) => state.restoring)
  const signIn = useAuthStore((state) => state.signIn)
  const navigate = useNavigate()
  const location = useLocation()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const locationState = location.state as { from?: string; passwordChanged?: boolean } | null
  const destination = locationState?.from ?? '/dashboard'
  if (valid) return <Navigate to={destination} replace />
  // Wait for a session restore before offering the form, so a reload doesn't flash it.
  if (restoring) return <AppLoading />
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setPending(true)
    try {
      await signIn(username.trim(), password)
      navigate(destination, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid username or password')
    } finally {
      setPending(false)
    }
  }
  return (
    <main className="grid min-h-screen bg-canvas lg:grid-cols-2">
      <div className="fixed right-4 top-4 z-10">
        <ThemeMenu />
      </div>

      <section className="hidden bg-panel p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3">
          <span aria-hidden="true" className="h-8 w-[3px] shrink-0 bg-red" />
          <span className="text-lg font-semibold">Sentinel</span>
        </div>
        <div className="max-w-lg">
          <p className="eyebrow">Operations intelligence</p>
          <h1 className="mt-4 text-[40px] font-light leading-[48px]">
            See failures before they become outages.
          </h1>
          <p className="mt-6 max-w-md text-base text-ink-muted">
            Predictive monitoring for the servers and machines that support your organization’s
            critical services.
          </p>
        </div>
        <p className="text-sm text-ink-muted">Infrastructure reliability workspace</p>
      </section>

      <section className="flex items-center justify-center p-5 sm:p-8">
        <div className="w-full max-w-[340px]">
          <div className="mb-10 flex items-center gap-3 lg:hidden">
            <span aria-hidden="true" className="h-8 w-[3px] shrink-0 bg-red" />
            <span className="text-lg font-semibold">Sentinel</span>
          </div>

          <p className="eyebrow">Operations sign in</p>
          <h1 className="mt-2 text-[26px] font-bold leading-8">Welcome back</h1>
          <p className="mt-2 text-sm text-ink-muted">
            Sign in to monitor infrastructure health and predicted failures.
          </p>

          <form className="mt-8 space-y-5" onSubmit={submit} noValidate>
            <label className="eyebrow block" htmlFor="username">
              Username
              <input
                className="input mt-2"
                id="username"
                type="text"
                autoComplete="username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
              />
            </label>
            <label className="eyebrow block" htmlFor="password">
              Password
              <input
                className="input mt-2"
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
            {locationState?.passwordChanged && !error && (
              <p className="bg-positive-surface px-3 py-2 text-sm font-semibold text-ink" role="status">
                Password changed. Sign in with your new password.
              </p>
            )}
            {error && (
              <p className="bg-critical-surface px-3 py-2 text-sm font-semibold text-critical" role="alert">
                {error}
              </p>
            )}
            <Button className="w-full" type="submit" disabled={pending}>
              <LockKeyhole size={16} strokeWidth={1.5} />
              {pending ? 'Signing in…' : 'Sign in securely'}
            </Button>
          </form>
        </div>
      </section>
    </main>
  )
}
