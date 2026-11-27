import { useEffect } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { restoreSession } from '../shared/lib/Api'
import { ErrorBoundary } from '../shared/ui/ErrorBoundary'
import { ProtectedRoute } from '../features/auth/ProtectedRoute'
import { isSessionValid, useAuthStore } from '../features/auth/AuthStore'
import { LoginPage } from '../features/auth/LoginPage'
import { loadPreferences } from '../features/settings/SettingsApi'
import { useTimeZoneStore } from '../shared/lib/UseFormatTime'
import { AppShell } from '../features/shell/AppShell'
import { useThemeStore } from '../features/theme/ThemeStore'
import { appRoutes } from './AppRoutes'
import { AppLoading } from '../shared/ui/AppLoading'

function SessionRestorer() {
  useEffect(() => {
    // The access token is in memory only, so a page load starts signed out;
    // the httpOnly refresh cookie, if there is one, brings the session back.
    void restoreSession()
  }, [])
  return null
}

function PreferencesLoader() {
  const username = useAuthStore((state) => state.user?.username)
  useEffect(() => {
    // Signed in: the account's theme and zone win over this device's cache.
    // Signed out: times fall back to this device's zone.
    if (username) void loadPreferences()
    else useTimeZoneStore.getState().setTimeZone(null)
  }, [username])
  return null
}

function ThemeController() {
  const theme = useThemeStore((state) => state.theme)
  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const applyTheme = () => {
      const root = document.documentElement
      root.classList.add('theme-switching')
      root.classList.toggle('dark', theme === 'dark' || (theme === 'system' && media.matches))
      requestAnimationFrame(() => root.classList.remove('theme-switching'))
    }
    applyTheme(); media.addEventListener('change', applyTheme)
    return () => media.removeEventListener('change', applyTheme)
  }, [theme])
  return null
}

function IndexRedirect() {
  const valid = useAuthStore(isSessionValid)
  const restoring = useAuthStore((state) => state.restoring)
  if (restoring) return <AppLoading />
  return <Navigate to={valid ? '/dashboard' : '/login'} replace />
}

export function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <ThemeController />
        <SessionRestorer />
        <PreferencesLoader />
        <Routes>
          <Route path="/" element={<IndexRedirect />} />
          <Route path="/login" element={<LoginPage />} />
          {/* Changing a password moved into Profile and settings. */}
          <Route path="/change-password" element={<Navigate to="/settings#security" replace />} />
          {appRoutes.map(({ path, Component, permission }) => (
            <Route
              key={path}
              path={path}
              element={
                <ProtectedRoute permission={permission} frame={(content) => <AppShell>{content}</AppShell>}>
                  <AppShell>
                    <Component />
                  </AppShell>
                </ProtectedRoute>
              }
            />
          ))}
          <Route path="*" element={<IndexRedirect />} />
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  )
}
