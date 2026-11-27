// Pure helpers for the RCA rating control and the accuracy section. Import-free
// so node --test can load it.

/** 0.75 -> "75%", null -> an em dash. */
export function formatPct(accuracy: number | null) {
  return accuracy === null ? '—' : `${Math.round(accuracy * 100)}%`
}

/** "75% right · 4 of 12 RCAs rated". */
export function accuracyHeadline(rated: number, total: number, accuracy: number | null) {
  return `${formatPct(accuracy)} right · ${rated} of ${total} RCAs rated`
}

/** Most frequent first; ties by the cause said, then the cause it was. */
export function sortCorrections<T extends { said: string; was: string; count: number }>(corrections: T[]) {
  return [...corrections].sort((a, b) => b.count - a.count || a.said.localeCompare(b.said) || a.was.localeCompare(b.was))
}

/** The causes an operator can name as the real one: everything but the one the RCA gave. */
export function offerCauses(all: string[], rated: string) {
  return all.filter((cause) => cause !== rated)
}

/** "Rated right" or "Rated wrong · was Disk I/O". */
export function ratedText(rating: 'right' | 'wrong', correctCauseLabel: string | null) {
  if (rating === 'right') return 'Rated right'
  return correctCauseLabel ? `Rated wrong · was ${correctCauseLabel}` : 'Rated wrong'
}
