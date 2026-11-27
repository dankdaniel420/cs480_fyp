import { Bell, Check, KeyRound, Laptop, LogOut, Monitor, Moon, Palette, Sun, UserRound } from 'lucide-react'
import { Checkbox, RadioGroup, Switch } from 'radix-ui'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { browserTimeZone, formatTime, supportedTimeZones } from '../../shared/lib/Time'
import { useFormatTime, useTimeZone, useTimeZoneStore } from '../../shared/lib/UseFormatTime'
import { usePolledData } from '../../shared/lib/UsePolledData'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { SearchSelect } from '../../shared/ui/SearchSelect'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { ErrorState, LoadingState } from '../../shared/ui/States'
import { useAuthStore } from '../auth/AuthStore'
import { type Theme, useThemeStore } from '../theme/ThemeStore'
import {
  changePassword,
  endSession,
  fetchPreferences,
  fetchProfile,
  fetchSessions,
  type NotificationEvent,
  type Preferences,
  saveTheme,
  signOutEverywhere,
  updatePreferences,
  type UserSession,
} from './SettingsApi'

// Nothing here changes on its own; it only needs to load once per visit.
const ONCE = 24 * 60 * 60_000
const SESSIONS_SHOWN = 5

type Notice = { tone: 'error' | 'positive'; text: string } | null

function message(cause: unknown, fallback: string) {
  return cause instanceof Error ? cause.message : fallback
}

function NoticeLine({ notice }: { notice: Notice }) {
  if (!notice) return null
  return (
    <p
      className={`mt-4 p-4 text-sm font-semibold ${notice.tone === 'error' ? 'bg-critical-surface text-critical' : 'bg-positive-surface text-positive'}`}
      role={notice.tone === 'error' ? 'alert' : 'status'}
    >
      {notice.text}
    </p>
  )
}

function Section({ id, icon, title, description, children }: { id: string; icon: ReactNode; title: string; description: string; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-24" aria-labelledby={`${id}-heading`}>
      <h2 id={`${id}-heading`} className="flex items-center gap-2 text-base font-semibold text-ink">{icon}{title}</h2>
      <p className="mt-1 text-sm text-ink-muted">{description}</p>
      <div className="mt-5">{children}</div>
    </section>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="contents">
      <dt className="border-b border-rule py-2 text-ink-muted">{label}</dt>
      <dd className="border-b border-rule py-2 text-ink">{children}</dd>
    </div>
  )
}

function ProfileSection() {
  const profile = usePolledData(fetchProfile, ONCE)
  const formatTime = useFormatTime()
  const data = profile.data
  if (profile.error) return <ErrorState message={profile.error} onRetry={() => void profile.reload()} />
  if (!data) return <LoadingState label="Loading your profile…" slowHint="The gateway is slow to respond." />
  return (
    <Section id="profile" icon={<UserRound aria-hidden="true" size={16} strokeWidth={1.5} />} title="Profile" description="Set by an admin. Ask one if something here is wrong.">
      <dl className="grid grid-cols-[160px_1fr] text-sm">
        <Row label="Name">{data.name}</Row>
        <Row label="Username">{data.username}</Row>
        <Row label="Email">{data.email ?? <span className="text-ink-muted">Not set. Ask an admin to add one.</span>}</Row>
        <Row label="Role"><span className="capitalize">{data.role}</span></Row>
        <Row label="Last sign-in">
          {data.last_sign_in_at ? formatTime(data.last_sign_in_at) : <span className="text-ink-muted">This is your first sign-in</span>}
        </Row>
      </dl>
    </Section>
  )
}

/** "Chrome on Linux", enough to tell your own devices apart. */
function device(userAgent: string | null) {
  if (!userAgent) return 'Unknown device'
  const browser = /Edg\//.test(userAgent) ? 'Edge' : /Firefox\//.test(userAgent) ? 'Firefox' : /Chrome\//.test(userAgent) ? 'Chrome' : /Safari\//.test(userAgent) ? 'Safari' : 'A browser'
  const system = /Windows/.test(userAgent) ? 'Windows' : /Android/.test(userAgent) ? 'Android' : /iPhone|iPad/.test(userAgent) ? 'iOS' : /Mac OS/.test(userAgent) ? 'macOS' : /Linux/.test(userAgent) ? 'Linux' : null
  return system ? `${browser} on ${system}` : browser
}

function SecuritySection() {
  const navigate = useNavigate()
  const formatTime = useFormatTime()
  const sessions = usePolledData(fetchSessions, ONCE)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [notice, setNotice] = useState<Notice>(null)
  const [sessionNotice, setSessionNotice] = useState<Notice>(null)
  const [pending, setPending] = useState(false)
  const [showAll, setShowAll] = useState(false)
  const allSessions = sessions.data ?? []
  // Every sign-in opens a session that lives a week: show the newest few.
  const shown = showAll ? allSessions : allSessions.slice(0, SESSIONS_SHOWN)

  // Both end this browser's session too: the server revokes every refresh token.
  const signOutHere = (passwordChanged = false) => {
    useAuthStore.setState({ accessToken: null, expiresAt: null, user: null })
    navigate('/login', { replace: true, state: passwordChanged ? { passwordChanged: true } : undefined })
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setNotice(null)
    if (next.length < 8) return setNotice({ tone: 'error', text: 'Your new password must be at least 8 characters.' })
    if (next !== confirm) return setNotice({ tone: 'error', text: "The new passwords don't match." })
    setPending(true)
    try {
      await changePassword(current, next)
      signOutHere(true)
    } catch (cause) {
      setNotice({ tone: 'error', text: message(cause, 'Could not change your password') })
      setPending(false)
    }
  }

  async function end(session: UserSession) {
    setSessionNotice(null)
    try {
      await endSession(session.id)
      setSessionNotice({ tone: 'positive', text: `Signed out ${device(session.user_agent)}.` })
    } catch (cause) {
      setSessionNotice({ tone: 'error', text: message(cause, 'Could not sign out that session') })
    }
    void sessions.reload()
  }

  async function everywhere() {
    try {
      await signOutEverywhere()
      signOutHere()
    } catch (cause) {
      setSessionNotice({ tone: 'error', text: message(cause, 'Could not sign out everywhere') })
    }
  }

  return (
    <Section id="security" icon={<KeyRound aria-hidden="true" size={16} strokeWidth={1.5} />} title="Security" description="Your password and where you're signed in.">
      <form className="grid gap-4 md:grid-cols-3" onSubmit={submit} noValidate aria-label="Change password">
        <label className="block eyebrow" htmlFor="current-password">
          Current password
          <input id="current-password" className="input mt-2 h-10" type="password" autoComplete="current-password" value={current} onChange={(event) => setCurrent(event.target.value)} />
        </label>
        <label className="block eyebrow" htmlFor="new-password">
          New password
          <input id="new-password" className="input mt-2 h-10" type="password" autoComplete="new-password" value={next} onChange={(event) => setNext(event.target.value)} />
        </label>
        <label className="block eyebrow" htmlFor="confirm-password">
          Confirm new password
          <input id="confirm-password" className="input mt-2 h-10" type="password" autoComplete="new-password" value={confirm} onChange={(event) => setConfirm(event.target.value)} />
        </label>
        <div className="md:col-span-3">
          <p className="text-xs text-ink-muted">Changing it signs you out everywhere, including here.</p>
          <Button className="mt-3" type="submit" disabled={pending}>{pending ? 'Changing…' : 'Change password'}</Button>
          <NoticeLine notice={notice} />
        </div>
      </form>

      <div className="mt-8 border-t border-rule pt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="font-semibold text-ink">Where you're signed in</h3>
          <Button variant="secondary" className="h-9" onClick={() => void everywhere()}><LogOut aria-hidden="true" size={16} strokeWidth={1.5} />Sign out everywhere</Button>
        </div>
        {sessions.error ? <p className="mt-3 text-sm text-critical" role="alert">{sessions.error}</p> : null}
        <ul className="mt-3 divide-y divide-rule" aria-label="Sessions">
          {shown.map((session) => (
            <li key={session.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="flex items-center gap-3">
                <Monitor aria-hidden="true" size={16} strokeWidth={1.5} className="text-ink-muted" />
                <div>
                  <p className="text-sm font-semibold text-ink">
                    {device(session.user_agent)}
                    {session.current ? <StatusBadge tone="positive" className="ml-3">This device</StatusBadge> : null}
                  </p>
                  <p className="text-xs text-ink-muted">{session.ip ?? 'Unknown address'} · since {formatTime(session.issued_at)}</p>
                </div>
              </div>
              {!session.current ? (
                <Button variant="ghost" className="h-8 px-2 text-xs" onClick={() => void end(session)} aria-label={`Sign out ${device(session.user_agent)}`}>Sign out</Button>
              ) : null}
            </li>
          ))}
        </ul>
        {allSessions.length > SESSIONS_SHOWN ? (
          <Button variant="ghost" className="h-8 px-2 text-xs" onClick={() => setShowAll(!showAll)}>
            {showAll ? 'Show fewer' : `Show all ${allSessions.length} sessions`}
          </Button>
        ) : null}
        <NoticeLine notice={sessionNotice} />
      </div>
    </Section>
  )
}

const THEMES: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Laptop },
]

function PreferencesSection() {
  const theme = useThemeStore((state) => state.theme)
  const chosenZone = useTimeZoneStore((state) => state.timeZone)
  const zoneInEffect = useTimeZone()
  const here = browserTimeZone()
  const [zone, setZone] = useState(chosenZone ?? '')
  const [notice, setNotice] = useState<Notice>(null)

  async function chooseTheme(value: string) {
    setNotice(null)
    try {
      await saveTheme(value as Theme)
      setNotice({ tone: 'positive', text: 'Theme saved to your account.' })
    } catch (cause) {
      setNotice({ tone: 'error', text: message(cause, 'Could not save your theme') })
    }
  }

  async function saveZone(timeZone: string | null) {
    setNotice(null)
    try {
      const saved = await updatePreferences({ timezone: timeZone })
      useTimeZoneStore.getState().setTimeZone(saved.timezone)
      setZone(saved.timezone ?? '')
      setNotice({ tone: 'positive', text: saved.timezone ? `Times now show in ${saved.timezone}.` : `Times now follow this device (${here}).` })
    } catch (cause) {
      setNotice({ tone: 'error', text: message(cause, 'Could not save your timezone') })
    }
  }

  return (
    <Section id="preferences" icon={<Palette aria-hidden="true" size={16} strokeWidth={1.5} />} title="Preferences" description="Saved to your account, so they follow you to any browser.">
      <fieldset>
        <legend className="eyebrow">Theme</legend>
        <RadioGroup.Root className="mt-3 flex flex-wrap gap-x-6 gap-y-3" value={theme} onValueChange={(value) => void chooseTheme(value)} aria-label="Theme">
          {THEMES.map(({ value, label, icon: Icon }) => (
            <div key={value} className="flex items-center gap-2">
              <RadioGroup.Item
                id={`theme-${value}`}
                value={value}
                className="grid size-4 shrink-0 cursor-pointer place-items-center rounded-full border border-line bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring data-[state=checked]:border-ink"
              >
                <RadioGroup.Indicator className="block size-2 rounded-full bg-ink" />
              </RadioGroup.Item>
              <label htmlFor={`theme-${value}`} className="flex cursor-pointer items-center gap-2 text-sm text-ink">
                <Icon aria-hidden="true" size={16} strokeWidth={1.5} />{label}
              </label>
            </div>
          ))}
        </RadioGroup.Root>
      </fieldset>

      <form
        className="mt-6"
        aria-label="Choose a timezone"
        onSubmit={(event) => {
          event.preventDefault()
          void saveZone(zone.trim() || null)
        }}
      >
        <label className="block eyebrow" htmlFor="timezone">Timezone</label>
        <p className="mt-1 text-xs text-ink-muted">
          Every time on screen is shown in {zoneInEffect} ({formatTime(new Date(), 'time', zoneInEffect).split(' ').at(-1)}){chosenZone ? '' : ', this device\'s zone'}.
        </p>
        <div className="mt-2 flex flex-wrap gap-2">
          <SearchSelect id="timezone" label="Timezone" className="max-w-sm" placeholder={`This device's zone (${here})`} value={zone} onChange={setZone} options={supportedTimeZones().map((name) => ({ value: name, label: name }))} />
          <Button type="submit" className="h-10">Save timezone</Button>
          {chosenZone ? <Button type="button" variant="secondary" className="h-10" onClick={() => void saveZone(null)}>Use this device's zone</Button> : null}
        </div>
      </form>
      <NoticeLine notice={notice} />
    </Section>
  )
}

const EVENTS: Record<NotificationEvent, { label: string; detail: string }> = {
  'alert.confirmed': { label: 'Confirmed alerts', detail: 'The judge confirms a flagged host.' },
  'alert.inconclusive': { label: 'Inconclusive alerts', detail: 'A flag below the confirm threshold. Can be noisy.' },
  'alert.acknowledged': { label: 'Acknowledgements', detail: 'Someone else takes ownership of an alert.' },
  'threshold.changed': { label: 'Threshold changes', detail: "Someone else changes the judge's thresholds." },
}

function NotificationsForm({ preferences }: { preferences: Preferences }) {
  const [events, setEvents] = useState(preferences.notifications.events)
  const [inApp, setInApp] = useState(preferences.notifications.channels.in_app)
  const [notice, setNotice] = useState<Notice>(null)
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setNotice(null)
    setPending(true)
    try {
      await updatePreferences({ notifications: { events, channels: { ...preferences.notifications.channels, in_app: inApp } } })
      setNotice({ tone: 'positive', text: 'Notification settings saved.' })
    } catch (cause) {
      setNotice({ tone: 'error', text: message(cause, 'Could not save your notification settings') })
    } finally {
      setPending(false)
    }
  }

  const toggle = (name: NotificationEvent, on: boolean) => setEvents(on ? [...events, name] : events.filter((event) => event !== name))

  return (
    <form onSubmit={submit} aria-label="Notification settings">
      <fieldset>
        <legend className="eyebrow">Tell me about</legend>
        <div className="mt-3 space-y-3">
          {preferences.allowed_events.map((name) => (
            <div key={name} className="flex items-start gap-3">
              <Checkbox.Root
                id={`event-${name}`}
                checked={events.includes(name)}
                onCheckedChange={(checked) => toggle(name, checked === true)}
                className="mt-0.5 grid size-4 shrink-0 cursor-pointer place-items-center rounded-sm border border-line bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring data-[state=checked]:border-ink data-[state=checked]:bg-ink data-[state=checked]:text-on-ink"
              >
                <Checkbox.Indicator><Check aria-hidden="true" size={12} strokeWidth={1.5} /></Checkbox.Indicator>
              </Checkbox.Root>
              <label htmlFor={`event-${name}`} className="cursor-pointer text-sm">
                <span className="block font-semibold text-ink">{EVENTS[name].label}</span>
                <span className="block text-ink-muted">{EVENTS[name].detail}</span>
              </label>
            </div>
          ))}
        </div>
      </fieldset>

      <div className="mt-6 flex items-center gap-3">
        <Switch.Root
          id="in-app"
          checked={inApp}
          onCheckedChange={setInApp}
          className="flex h-[18px] w-8 shrink-0 cursor-pointer items-center rounded-sm border border-line bg-surface px-0.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring data-[state=checked]:border-ink data-[state=checked]:bg-ink"
        >
          <Switch.Thumb className="block size-3 bg-ink-muted data-[state=checked]:translate-x-3.5 data-[state=checked]:bg-on-ink" />
        </Switch.Root>
        <label htmlFor="in-app" className="cursor-pointer text-sm font-semibold text-ink">In-app, in the bell at the top of the page</label>
      </div>
      <p className="mt-3 text-xs text-ink-muted">Email notifications aren't available yet.</p>

      <Button className="mt-5" type="submit" disabled={pending}>{pending ? 'Saving…' : 'Save notification settings'}</Button>
      <NoticeLine notice={notice} />
    </form>
  )
}

function NotificationsSection() {
  const preferences = usePolledData(fetchPreferences, ONCE)
  return (
    <Section id="notifications" icon={<Bell aria-hidden="true" size={16} strokeWidth={1.5} />} title="Notifications" description="What reaches you while you're not watching the dashboard. You can only pick what your role lets you see.">
      {preferences.error ? <ErrorState message={preferences.error} onRetry={() => void preferences.reload()} /> : null}
      {preferences.data ? <NotificationsForm preferences={preferences.data} /> : !preferences.error ? <LoadingState label="Loading your notification settings…" slowHint="The gateway is slow to respond." /> : null}
    </Section>
  )
}

export function SettingsPage() {
  const { hash } = useLocation()

  // Deep links such as /settings#security (the old change-password page).
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' })
  }, [hash])

  return (
    <div className="space-y-8">
      <PageHeader section="Your account" title="Profile and settings" />
      <ProfileSection />
      <SecuritySection />
      <PreferencesSection />
      <NotificationsSection />
    </div>
  )
}
