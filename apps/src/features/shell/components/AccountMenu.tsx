import { KeyRound, LogOut, UserCog } from 'lucide-react'
import { DropdownMenu } from 'radix-ui'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '../../auth/AuthStore'

export function AccountMenu() {
  const navigate = useNavigate()
  const user = useAuthStore((state) => state.user)
  const signOut = useAuthStore((state) => state.signOut)
  const initials = user?.name.split(' ').map((part) => part[0]).join('').slice(0, 2)

  const logout = () => {
    signOut()
    navigate('/login', { replace: true })
  }

  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <button className="grid size-8 cursor-pointer place-items-center rounded-full bg-panel text-xs font-semibold text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring" aria-label="Open account menu">{initials}</button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content className="menu-content w-56" align="end" sideOffset={8}>
          <DropdownMenu.Label className="menu-label">
            <span className="block text-sm font-semibold text-ink">{user?.name}</span>
            <span className="block truncate font-normal text-ink-muted">{user?.username}</span>
            <span className="mt-1 block text-xs font-semibold capitalize text-ink-muted">{user?.role}</span>
          </DropdownMenu.Label>
          <DropdownMenu.Separator className="my-1 h-px bg-rule" />
          <DropdownMenu.Item className="menu-item" onSelect={() => navigate('/settings')}>
            <UserCog size={16} strokeWidth={1.5} />Profile and settings
          </DropdownMenu.Item>
          <DropdownMenu.Item className="menu-item" onSelect={() => navigate('/settings#security')}>
            <KeyRound size={16} strokeWidth={1.5} />Change password
          </DropdownMenu.Item>
          <DropdownMenu.Item className="menu-item" onSelect={logout}>
            <LogOut size={16} strokeWidth={1.5} />Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
