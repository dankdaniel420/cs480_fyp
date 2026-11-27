import { Check, Copy, KeyRound, UserPlus } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { usePolledData } from '../../shared/lib/UsePolledData'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { ErrorState, LoadingState } from '../../shared/ui/States'
import { Select } from '../../shared/ui/Select'
import { useAuthStore } from '../auth/AuthStore'
import { createUser, fetchUsers, type ManagedUser, ROLES, updateUser } from './AdminApi'

// Users change rarely and only through this page: poll slowly.
const USERS_POLL_MS = 5 * 60_000

function CreateUserForm({ onCreated }: { onCreated: () => void }) {
  const [username, setUsername] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('viewer')
  const [error, setError] = useState<string | null>(null)
  const [created, setCreated] = useState<{ username: string; password: string } | null>(null)
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setCreated(null)
    setPending(true)
    try {
      const result = await createUser({ username: username.trim(), name: name.trim(), role, email: email.trim() || null })
      setCreated({ username: result.user.username, password: result.temporary_password })
      setUsername('')
      setName('')
      setEmail('')
      setRole('viewer')
      onCreated()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not create the user')
    } finally {
      setPending(false)
    }
  }

  return (
    <form onSubmit={submit} aria-label="Add a user">
      <h2 className="flex items-center gap-2 text-base font-semibold text-ink"><UserPlus aria-hidden="true" size={16} strokeWidth={1.5} />Add a user</h2>
      <div className="mt-4 grid gap-4 md:grid-cols-[1fr_1fr_1fr_10rem_auto] md:items-end">
        <label className="block eyebrow" htmlFor="new-username">
          Username
          <input id="new-username" className="input mt-2 h-10" required autoComplete="off" value={username} onChange={(event) => setUsername(event.target.value)} />
        </label>
        <label className="block eyebrow" htmlFor="new-name">
          Full name
          <input id="new-name" className="input mt-2 h-10" required value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label className="block eyebrow" htmlFor="new-email">
          Email (optional)
          <input id="new-email" className="input mt-2 h-10" type="email" autoComplete="off" value={email} onChange={(event) => setEmail(event.target.value)} />
        </label>
        <div>
          <span className="eyebrow mb-2 block">Role</span>
          <Select label="Role for the new user" value={role} options={ROLES} onChange={setRole} />
        </div>
        <Button type="submit" disabled={pending}>Add user</Button>
      </div>
      {error ? <ErrorState message={error} /> : null}
      {created ? (
        <p className="mt-4 flex flex-wrap items-center gap-2 bg-positive-surface p-4 text-sm text-ink" role="status">
          <KeyRound aria-hidden="true" size={16} strokeWidth={1.5} className="text-positive" />
          Created <strong className="font-semibold">{created.username}</strong>. Temporary password, shown once:
          <code className="rounded-sm bg-surface px-2 py-0.5 font-mono">{created.password}</code>
          <CopyButton key={created.password} text={created.password} />
        </p>
      ) : null}
    </form>
  )
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <Button type="button" size="sm" variant="secondary" onClick={() => void copy()}>
      {copied ? <Check aria-hidden="true" size={14} strokeWidth={1.5} /> : <Copy aria-hidden="true" size={14} strokeWidth={1.5} />}
      {copied ? 'Copied' : 'Copy'}
    </Button>
  )
}

/** Set by an admin only: users can't change their own email (a takeover path once reset-by-email exists). */
function EmailCell({ user, disabled, onSave }: { user: ManagedUser; disabled: boolean; onSave: (email: string | null) => Promise<void> }) {
  const [value, setValue] = useState(user.email ?? '')
  const changed = value.trim() !== (user.email ?? '')
  return (
    <form
      className="flex items-center gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        void onSave(value.trim() || null)
      }}
    >
      <label className="sr-only" htmlFor={`email-${user.id}`}>Email for {user.username}</label>
      <input id={`email-${user.id}`} className="input h-9 min-w-48" type="email" placeholder="No email" value={value} disabled={disabled} onChange={(event) => setValue(event.target.value)} />
      {changed ? <Button type="submit" variant="secondary" className="h-9" disabled={disabled}>Save</Button> : null}
    </form>
  )
}

function UserRow({ user, isSelf, onChanged, onError }: { user: ManagedUser; isSelf: boolean; onChanged: () => void; onError: (message: string | null) => void }) {
  const [pending, setPending] = useState(false)

  async function change(update: { role?: string; is_active?: boolean; email?: string | null }) {
    setPending(true)
    onError(null)
    try {
      await updateUser(user.id, update)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not update the user')
    } finally {
      setPending(false)
      onChanged()
    }
  }

  return (
    <tr className={user.is_active ? '' : 'text-ink-muted'}>
      <td className="font-semibold">
        <p className="text-ink">{user.name}{isSelf ? <span className="ml-2 text-xs font-normal text-ink-muted">(you)</span> : null}</p>
        <p className="text-xs font-normal text-ink-muted">{user.username}</p>
      </td>
      <td>
        <EmailCell user={user} disabled={pending} onSave={(email) => change({ email })} />
      </td>
      <td className="w-44">
        {/* Your own role and status are another admin's call. */}
        <Select label={`Role for ${user.username}`} value={user.role} options={ROLES} disabled={pending || isSelf} onChange={(role) => void change({ role })} />
      </td>
      <td>
        <StatusBadge tone={user.is_active ? 'positive' : 'neutral'}>{user.is_active ? 'Active' : 'Deactivated'}</StatusBadge>
      </td>
      <td className="text-right">
        <Button variant="secondary" className="h-9" disabled={pending || isSelf} onClick={() => void change({ is_active: !user.is_active })}>
          {user.is_active ? 'Deactivate' : 'Reactivate'}
        </Button>
      </td>
    </tr>
  )
}

export function UsersPage() {
  const users = usePolledData(fetchUsers, USERS_POLL_MS)
  const me = useAuthStore((state) => state.user?.username)
  const [error, setError] = useState<string | null>(null)

  return (
    <div className="space-y-8">
      <PageHeader
        section="Administration"
        title="Users"
        description={<span>Viewers see everything and change nothing. Operators also acknowledge and label alerts. Admins also change thresholds, manage users and read the audit log.</span>}
      />

      <CreateUserForm onCreated={() => void users.reload()} />

      {users.error ? <ErrorState message={users.error} onRetry={() => void users.reload()} /> : null}
      {error ? <ErrorState message={error} /> : null}
      {users.data === null && !users.error ? <LoadingState label="Loading users…" skeleton="table" slowHint="The gateway is slow to respond." /> : null}

      {users.data ? (
        <section className="overflow-x-auto" aria-label="Users">
          <table className="data-table">
            <thead>
              <tr>
                <th>User</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th className="text-right"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {users.data.map((user) => (
                <UserRow
                  key={user.id}
                  user={user}
                  isSelf={user.username === me}
                  onChanged={() => void users.reload()}
                  onError={setError}
                />
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
    </div>
  )
}
