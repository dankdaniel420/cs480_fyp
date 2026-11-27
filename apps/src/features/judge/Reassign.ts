/** Who an incident can be handed to, and when the Reassign form may be confirmed. Pure: no imports. */

export type Assignee = { id: string; name: string; username: string; role: string }
export type AssigneeOption = { value: string; label: string }

/** The signed-in user is "Me" and comes first; the rest follow in the order given (the gateway sorts by name). */
export function assigneeOptions(assignees: Assignee[], meId: string): AssigneeOption[] {
  const me = assignees.find((a) => a.id === meId)
  const others = assignees.filter((a) => a.id !== meId).map((a) => ({ value: a.id, label: a.name }))
  return me ? [{ value: me.id, label: 'Me' }, ...others] : others
}

/** The first colleague, else me: the choice a hand-over most likely means. */
export function defaultAssignee(options: AssigneeOption[], meId: string): string {
  return options.find((o) => o.value !== meId)?.value ?? options[0]?.value ?? ''
}

/** A reason is required to hand it to someone else; taking it over needs none. */
export function canConfirm(assigneeId: string, meId: string, reason: string, pending: boolean): boolean {
  if (pending || !assigneeId) return false
  return assigneeId === meId || reason.trim().length > 0
}
