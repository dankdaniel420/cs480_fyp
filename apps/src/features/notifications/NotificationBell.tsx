import { Bell } from 'lucide-react'
import { DropdownMenu } from 'radix-ui'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { usePolledData } from '../../shared/lib/UsePolledData'
import { fetchInbox, fetchUnreadCount, type InboxItem, markAllRead, markRead } from './NotificationsApi'

// The notifier fans out every 30 s at most, so polling faster gains nothing.
const UNREAD_POLL_MS = 30_000

export function NotificationBell() {
  const navigate = useNavigate()
  const formatTime = useFormatTime()
  const unread = usePolledData(fetchUnreadCount, UNREAD_POLL_MS)
  const [items, setItems] = useState<InboxItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const count = unread.data?.unread ?? 0

  async function load(open: boolean) {
    if (!open) return
    setError(null)
    try {
      setItems(await fetchInbox(20))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load notifications')
    }
  }

  async function open(item: InboxItem) {
    if (!item.read_at) await markRead(item.id).catch(() => {})
    void unread.reload()
    navigate(item.link)
  }

  async function readAll() {
    await markAllRead().catch(() => {})
    void unread.reload()
    setItems((current) => current?.map((item) => ({ ...item, read_at: item.read_at ?? new Date().toISOString() })) ?? null)
  }

  return (
    <DropdownMenu.Root modal={false} onOpenChange={(isOpen) => void load(isOpen)}>
      <DropdownMenu.Trigger asChild>
        <button
          className="icon-button relative"
          type="button"
          aria-label={count ? `${count} unread notification${count === 1 ? '' : 's'}` : 'Notifications'}
        >
          <Bell size={20} strokeWidth={1.5} />
          {count ? (
            <span aria-hidden="true" className="absolute -right-0.5 -top-0.5 grid h-4 min-w-4 place-items-center bg-ink px-1 text-[11px] font-semibold leading-none text-on-ink">
              {count > 99 ? '99+' : count}
            </span>
          ) : null}
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content className="menu-content w-96 max-w-[calc(100vw-2rem)]" align="end" sideOffset={8}>
          <div className="flex items-center justify-between border-b border-rule px-3 py-2">
            <DropdownMenu.Label className="eyebrow">Notifications</DropdownMenu.Label>
            {count ? (
              <DropdownMenu.Item className="menu-item h-7 text-xs font-semibold underline" onSelect={(event) => { event.preventDefault(); void readAll() }}>
                Mark all read
              </DropdownMenu.Item>
            ) : null}
          </div>
          <div className="max-h-96 overflow-y-auto">
            {error ? <p className="px-3 py-3 text-sm text-critical" role="alert">{error}</p> : null}
            {items === null && !error ? <p className="px-3 py-3 text-sm text-ink-muted">Loading…</p> : null}
            {items?.length === 0 ? (
              <p className="px-3 py-6 text-center text-sm text-ink-muted">Nothing yet. Choose what reaches you in Profile and settings.</p>
            ) : null}
            {items?.map((item) => (
              <DropdownMenu.Item
                key={item.id}
                className="flex cursor-pointer select-none items-start gap-3 border-b border-rule px-3 py-3 outline-none data-highlighted:bg-panel"
                onSelect={() => void open(item)}
              >
                <span aria-hidden="true" className={`mt-1.5 size-2 shrink-0 ${item.read_at ? 'bg-transparent' : 'bg-ink'}`} />
                <span className="min-w-0">
                  <span className={`block text-sm ${item.read_at ? 'text-ink-muted' : 'font-semibold text-ink'}`}>
                    {item.title}
                    {item.read_at ? null : <span className="sr-only"> (unread)</span>}
                  </span>
                  <span className="mt-0.5 line-clamp-2 block text-xs text-ink-muted">{item.body}</span>
                  <span className="mt-1 block text-xs text-ink-muted">{formatTime(item.created_at)}</span>
                </span>
              </DropdownMenu.Item>
            ))}
          </div>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
