import { apiGet, apiSend } from '../../shared/lib/Api'
import type { RawUser } from '../auth/AuthStore'

export const ROLES = [
  { value: 'viewer', label: 'Viewer' },
  { value: 'operator', label: 'Operator' },
  { value: 'admin', label: 'Admin' },
]

export type ManagedUser = {
  id: string
  username: string
  name: string
  email: string | null
  role: string
  is_active: boolean
  must_change_password: boolean
  created_at: string
}

export type AuditEvent = {
  id: string
  occurred_at: string
  request_id: string | null
  actor_username: string | null
  actor_role: string | null
  action: string
  target_type: string | null
  target_id: string | null
  outcome: 'success' | 'denied' | 'failed'
  detail: Record<string, unknown>
  ip: string | null
}

export type AuditFilters = { actor: string; action: string; from: string; to: string }

export function fetchUsers() {
  return apiGet<ManagedUser[]>('/admin/users', 'Could not load users')
}

export function createUser(user: { username: string; name: string; role: string; email: string | null }) {
  return apiSend<{ user: RawUser; temporary_password: string }>('POST', '/admin/users', user, 'Could not create the user')
}

export function updateUser(id: string, change: { role?: string; is_active?: boolean; email?: string | null }) {
  return apiSend<ManagedUser>('PATCH', `/admin/users/${id}`, change, 'Could not update the user')
}

export function fetchAudit(filters: AuditFilters, offset: number, limit: number) {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  if (filters.actor) query.set('actor', filters.actor)
  if (filters.action) query.set('action', filters.action)
  // Dates are local midnights; `to` covers the whole of its day.
  if (filters.from) query.set('from', new Date(`${filters.from}T00:00`).toISOString())
  if (filters.to) query.set('to', new Date(new Date(`${filters.to}T00:00`).getTime() + 86_400_000).toISOString())
  return apiGet<{ items: AuditEvent[]; total: number }>(`/admin/audit?${query}`, 'Could not load the audit log')
}
