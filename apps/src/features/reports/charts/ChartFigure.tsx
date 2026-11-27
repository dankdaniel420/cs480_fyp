import type { ReactNode } from 'react'
import { Disclosure } from '../components/Disclosure'

/** A chart with its title (a label and "N of M"), in a replay the clock and dates it is on, and an optional footnote. */
export function ChartFigure({ title, clock, footnote, table, children }: { title: string; clock?: string | null; footnote?: ReactNode; table?: ReactNode; children: ReactNode }) {
  return (
    <figure className="chart-figure space-y-2">
      <figcaption>
        <p className="text-base font-semibold text-ink">{title}</p>
        {clock ? <p className="text-xs text-ink-muted">{clock}</p> : null}
      </figcaption>
      {children}
      {table ? <Disclosure summary="View as table">{table}</Disclosure> : null}
      {footnote ? <p className="text-[11px] text-ink-muted">{footnote}</p> : null}
    </figure>
  )
}
