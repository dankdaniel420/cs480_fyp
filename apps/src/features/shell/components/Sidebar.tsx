import { Dialog } from 'radix-ui'
import { NavLink } from 'react-router-dom'
import { appRoutes } from '../../../app/AppRoutes'
import { useAuthStore } from '../../auth/AuthStore'
import { POLL_INTERVAL_MS, usePolledData } from '../../../shared/lib/UsePolledData'
import { StatusBadge, type StatusTone } from '../../../shared/ui/StatusBadge'
import { fetchLatest, type LatestReading } from '../../metrics/DataApi'

function Brand() {
  return (
    <div className="flex items-center gap-3">
      <span aria-hidden="true" className="h-8 w-[3px] shrink-0 bg-red" />
      <div className="min-w-0 leading-tight">
        <p className="truncate text-lg font-semibold text-ink">Sentinel</p>
        <p className="text-xs text-ink-muted">Operations center</p>
      </div>
    </div>
  )
}

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const permissions = useAuthStore((state) => state.user?.permissions)
  // Only the pages the user's role opens; the gateway enforces it either way.
  const navigationRoutes = appRoutes.filter((route) => route.navigation && (!route.permission || permissions?.includes(route.permission)))
  const sections = [...new Set(navigationRoutes.map((route) => route.navigation?.section))]
  return (
    <nav className="space-y-6" aria-label="Primary navigation">
      {sections.map((section) => (
        <div key={section}>
          <p className="eyebrow mb-2 px-4">{section}</p>
          <div>
        {navigationRoutes.filter((route) => route.navigation?.section === section).map((route) => {
          const navigation = route.navigation
          if (!navigation) return null
          const Icon = navigation.icon
          return (
            <NavLink to={route.path} onClick={onNavigate} className="sidebar-link" key={route.path} aria-label={navigation.label}>
              <Icon aria-hidden="true" size={16} strokeWidth={1.5} />
              {navigation.label}
            </NavLink>
          )
        })}
          </div>
        </div>
      ))}
    </nav>
  )
}

// Counted from the data service, not assumed: a host is current when its
// newest reading is in the feed's newest bucket.
function hostStatus(readings: LatestReading[] | null, error: string | null): { title: string; detail: string; tone: StatusTone } {
  if (error) return { title: 'Data service unreachable', detail: 'Retrying every minute', tone: 'critical' }
  if (readings === null) return { title: 'Checking hosts', detail: 'Waiting for the data service', tone: 'neutral' }
  if (readings.length === 0) return { title: 'No hosts reporting', detail: 'Nothing ingested yet', tone: 'neutral' }
  const newest = readings.reduce((max, reading) => (reading.time > max ? reading.time : max), '')
  const current = readings.filter((reading) => reading.time === newest).length
  return {
    title: 'Hosts reporting',
    detail: `${current} of ${readings.length} in the newest bucket`,
    tone: current === readings.length ? 'positive' : 'warning',
  }
}

function CollectorStatus() {
  const readings = usePolledData(fetchLatest, POLL_INTERVAL_MS)
  const status = hostStatus(readings.data, readings.error)
  return (
    <div>
      <StatusBadge tone={status.tone}>{status.title}</StatusBadge>
      <p className="mt-1 text-xs text-ink-muted">{status.detail}</p>
    </div>
  )
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <Brand />
      <div className="mt-10 flex-1"><Navigation onNavigate={onNavigate} /></div>
      <div className="border-t border-rule pt-4"><CollectorStatus /></div>
    </div>
  )
}

export function Sidebar({ collapsed }: { collapsed: boolean }) {
  return (
    <aside className={`fixed bottom-0 left-0 top-14 z-20 hidden print:hidden w-60 border-r border-rule bg-surface px-4 py-6 transition-transform duration-200 lg:block ${collapsed ? '-translate-x-full' : 'translate-x-0'}`} aria-hidden={collapsed} inert={collapsed ? true : undefined}>
      <SidebarContent />
    </aside>
  )
}

export function MobileSidebar({ onNavigate }: { onNavigate: () => void }) {
  return (
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-x-0 bottom-0 top-14 z-40 bg-overlay lg:hidden" />
      <Dialog.Content className="fixed bottom-0 left-0 top-14 z-50 w-60 border-r border-rule bg-surface px-4 py-6 outline-none lg:hidden">
        <Dialog.Title className="sr-only">Navigation</Dialog.Title>
        <SidebarContent onNavigate={onNavigate} />
      </Dialog.Content>
    </Dialog.Portal>
  )
}
