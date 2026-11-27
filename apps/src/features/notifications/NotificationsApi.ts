import { apiGet, apiSend } from '../../shared/lib/Api'

export type InboxItem = {
  id: string
  event: string
  subject_id: string
  title: string
  body: string
  link: string
  created_at: string
  read_at: string | null
}

export function fetchUnreadCount() {
  return apiGet<{ unread: number }>('/me/notifications/unread-count', 'Could not load notifications')
}

export function fetchInbox(limit = 20) {
  return apiGet<InboxItem[]>(`/me/notifications?limit=${limit}`, 'Could not load notifications')
}

export function markRead(id: string) {
  return apiSend<InboxItem>('POST', `/me/notifications/${id}/read`, undefined, 'Could not mark it read')
}

export function markAllRead() {
  return apiSend<{ unread: number }>('POST', '/me/notifications/read-all', undefined, 'Could not mark them read')
}
