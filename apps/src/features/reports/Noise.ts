// Where the false alarms came from: the Report's "Noisiest hosts". Import-free so node --test can load it.

type HostFigures = { key: string; confirmed: number; labelled: number; labelled_false: number }

/** Hosts with an alert labelled a false alarm, most false alarms first, then the larger share, then by name; at most `limit`. */
export function noisiestHosts<T extends HostFigures>(hosts: T[], limit = 5): T[] {
  const shareOf = (h: T) => (h.labelled > 0 ? h.labelled_false / h.labelled : 0)
  return hosts
    .filter((h) => h.labelled_false > 0)
    .sort((a, b) => b.labelled_false - a.labelled_false || shareOf(b) - shareOf(a) || a.key.localeCompare(b.key))
    .slice(0, limit)
}
