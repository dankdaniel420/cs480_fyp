// `ackBy` is the acknowledging user's id (Acknowledgement.by), null while unowned.
export function ownerMatches(owner: string, ackBy: string | null | undefined, userId: string | undefined): boolean {
  if (owner === 'unowned') return !ackBy
  if (owner === 'owned') return Boolean(ackBy)
  if (owner === 'mine') return Boolean(ackBy) && ackBy === userId
  return true
}
