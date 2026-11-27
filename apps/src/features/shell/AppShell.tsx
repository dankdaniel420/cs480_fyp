import { Dialog } from 'radix-ui'
import { type ReactNode, useState } from 'react'
import { matchPath, useLocation } from 'react-router-dom'
import { appRoutes, workspaceBreadcrumb } from '../../app/AppRoutes'
import { MobileSidebar, Sidebar } from './components/Sidebar'
import { Topbar } from './components/Topbar'

export function AppShell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const location = useLocation()
  const currentRoute = appRoutes.find((route) => matchPath(route.path, location.pathname))
  const breadcrumbItems = [
    workspaceBreadcrumb,
    ...(currentRoute?.parent ? [currentRoute.parent] : []),
    { label: currentRoute?.breadcrumbLabel ?? workspaceBreadcrumb.label },
  ]

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <Dialog.Root open={mobileOpen} onOpenChange={setMobileOpen}>
        <MobileSidebar onNavigate={() => setMobileOpen(false)} />
        <Topbar breadcrumbItems={breadcrumbItems} sidebarCollapsed={sidebarCollapsed} onSidebarCollapsedChange={setSidebarCollapsed} />
        <Sidebar collapsed={sidebarCollapsed} />
        <div className={`min-h-[calc(100vh-3.5rem)] print:ml-0 print:min-h-0 transition-[margin] duration-200 ${sidebarCollapsed ? 'lg:ml-0' : 'lg:ml-60'}`}>
          <main className="mx-auto w-full max-w-7xl p-4 md:p-8 print:max-w-none print:p-0">{children}</main>
        </div>
      </Dialog.Root>
    </div>
  )
}
