import { Menu, PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { Dialog, Toggle } from 'radix-ui'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { POLL_INTERVAL_MS, usePolledData } from '../../../shared/lib/UsePolledData'
import type { BreadcrumbItem } from '../../../shared/ui/Breadcrumb'
import { Breadcrumb } from '../../../shared/ui/Breadcrumb'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import { fetchLatest } from '../../metrics/DataApi'
import { NotificationBell } from '../../notifications/NotificationBell'
import { ThemeMenu } from '../../theme/ThemeMenu'
import { replayLabel } from '../ReplayClock'
import { AccountMenu } from './AccountMenu'

/** Readings carry the replayed export's dates, alerts today's: say which clock the data runs on. */
function ReplayBadge() {
  const formatTime = useFormatTime()
  const readings = usePolledData(fetchLatest, POLL_INTERVAL_MS)
  const label = readings.updatedAt && replayLabel(readings.data, readings.updatedAt, formatTime)
  if (!label) return null
  return (
    <span className="mr-2" title={label}>
      <StatusBadge tone="info">
        <span className="sm:hidden">Replay data</span>
        <span className="hidden sm:inline">{label}</span>
      </StatusBadge>
    </span>
  )
}

type TopbarProps = {
  breadcrumbItems: BreadcrumbItem[]
  sidebarCollapsed: boolean
  onSidebarCollapsedChange: (collapsed: boolean) => void
}

export function Topbar({ breadcrumbItems, sidebarCollapsed, onSidebarCollapsedChange }: TopbarProps) {
  return (
    <header className="sticky top-0 z-50 flex print:hidden h-14 items-center justify-between border-b border-rule bg-surface px-6">
      <div className="flex items-center gap-3">
        <Dialog.Trigger asChild><button className="icon-button lg:hidden" type="button" aria-label="Open navigation"><Menu size={20} strokeWidth={1.5} /></button></Dialog.Trigger>
        <Toggle.Root
          className="icon-button hidden lg:inline-grid"
          pressed={!sidebarCollapsed}
          onPressedChange={(pressed) => onSidebarCollapsedChange(!pressed)}
          aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {sidebarCollapsed ? <PanelLeftOpen size={20} strokeWidth={1.5} /> : <PanelLeftClose size={20} strokeWidth={1.5} />}
        </Toggle.Root>
        <Breadcrumb items={breadcrumbItems} />
      </div>
      <div className="flex items-center gap-1"><ReplayBadge /><NotificationBell /><ThemeMenu /><AccountMenu /></div>
    </header>
  )
}
