/** The incident that stopped a reopen: the judge's 409 carries the host's open one as `error.current`. */
export function blockingIncidentId(body: unknown): string | null {
  const current = (body as { error?: { current?: { id?: unknown } } } | null)?.error?.current
  return typeof current?.id === 'string' ? current.id : null
}
