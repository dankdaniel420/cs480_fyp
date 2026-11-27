import { Activity, BarChart4, ClipboardList, FileText, Gavel, LayoutDashboard, type LucideIcon, ScrollText, Users } from 'lucide-react'
import type { ComponentType } from 'react'
import { AuditPage } from '../features/admin/AuditPage'
import { UsersPage } from '../features/admin/UsersPage'
import type { Permission } from '../features/auth/AuthStore'
import { BeforeAfterPage } from '../features/dashboard/BeforeAfterPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { HandoverPage } from '../features/handover/HandoverPage'
import { IncidentPage } from '../features/judge/IncidentPage'
import { JudgePage } from '../features/judge/JudgePage'
import { ThresholdsPage } from '../features/judge/ThresholdsPage'
import { VerdictPage } from '../features/judge/VerdictPage'
import { MetricsPage } from '../features/metrics/MetricsPage'
import { ModelHealthPage } from '../features/models/ModelHealthPage'
import { ReportPage } from '../features/reports/ReportPage'
import { SettingsPage } from '../features/settings/SettingsPage'

export type AppRoute = {
  path: string
  title: string
  breadcrumbLabel: string
  /** A page under another one, e.g. one verdict under the list: shown between the workspace and this page. */
  parent?: { label: string; href: string }
  Component: ComponentType
  /** What opening the page needs; the sidebar hides it from everyone else. None: any signed-in user. */
  permission?: Permission
  navigation?: {
    label: string
    icon: LucideIcon
    section: 'Monitoring' | 'Administration'
  }
}

export const workspaceBreadcrumb = { label: 'Reliability', href: '/dashboard' }

export const appRoutes: AppRoute[] = [
  {
    path: '/dashboard',
    title: 'Operations overview',
    breadcrumbLabel: 'Operations',
    Component: DashboardPage,
    permission: 'monitoring:read',
    navigation: { label: 'Overview', icon: LayoutDashboard, section: 'Monitoring' },
  },
  {
    path: '/metrics',
    title: 'Machine metrics',
    breadcrumbLabel: 'Metrics',
    Component: MetricsPage,
    permission: 'monitoring:read',
    navigation: { label: 'Metrics', icon: BarChart4, section: 'Monitoring' },
  },
  {
    path: '/judge',
    title: 'Incidents',
    breadcrumbLabel: 'Incidents',
    Component: JudgePage,
    permission: 'monitoring:read',
    navigation: { label: 'Incidents', icon: Gavel, section: 'Monitoring' },
  },
  {
    // Before /judge/:id, so the breadcrumb lookup (first match) finds it.
    path: '/judge/incidents/:id',
    title: 'Incident',
    breadcrumbLabel: 'Incident',
    parent: { label: 'Incidents', href: '/judge' },
    Component: IncidentPage,
    permission: 'monitoring:read',
  },
  {
    path: '/judge/:id',
    title: 'Verdict',
    breadcrumbLabel: 'Verdict',
    parent: { label: 'Incidents', href: '/judge' },
    Component: VerdictPage,
    permission: 'monitoring:read',
  },
  {
    path: '/handover',
    title: 'Handover',
    breadcrumbLabel: 'Handover',
    Component: HandoverPage,
    permission: 'monitoring:read',
    navigation: { label: 'Handover', icon: ClipboardList, section: 'Monitoring' },
  },
  {
    path: '/report',
    title: 'Report',
    breadcrumbLabel: 'Report',
    Component: ReportPage,
    permission: 'monitoring:read',
    navigation: { label: 'Report', icon: FileText, section: 'Monitoring' },
  },
  {
    // Demo mode, linked from the injector and the verdict; any signed-in user, not in the sidebar.
    path: '/demo/injections/:id',
    title: 'Before and after',
    breadcrumbLabel: 'Before and after',
    parent: { label: 'Overview', href: '/dashboard' },
    Component: BeforeAfterPage,
  },
  {
    // Not in the sidebar: the suggested host lines are approved in the Report's Alert noise section, which links here
    // for the global line, every host line and the history.
    path: '/thresholds',
    title: 'Confirmation thresholds',
    breadcrumbLabel: 'Confirmation thresholds',
    parent: { label: 'Report', href: '/report' },
    Component: ThresholdsPage,
    permission: 'monitoring:read',
  },
  {
    path: '/models',
    title: 'Model health',
    breadcrumbLabel: 'Model health',
    Component: ModelHealthPage,
    permission: 'models:view',
    navigation: { label: 'Model health', icon: Activity, section: 'Monitoring' },
  },
  {
    path: '/users',
    title: 'Users',
    breadcrumbLabel: 'Users',
    Component: UsersPage,
    permission: 'users:manage',
    navigation: { label: 'Users', icon: Users, section: 'Administration' },
  },
  {
    path: '/audit',
    title: 'Audit log',
    breadcrumbLabel: 'Audit log',
    Component: AuditPage,
    permission: 'audit:read',
    navigation: { label: 'Audit log', icon: ScrollText, section: 'Administration' },
  },
  {
    // Every role, from the account menu rather than the sidebar.
    path: '/settings',
    title: 'Profile and settings',
    breadcrumbLabel: 'Profile and settings',
    Component: SettingsPage,
  },
]
