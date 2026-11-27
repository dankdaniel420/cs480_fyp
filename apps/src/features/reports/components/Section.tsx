import type { ReactNode } from 'react'

/** A report section's heading and, in a replay, the clock and dates its figures are on. */
export function Section({ id, title, clock, children }: { id: string; title: string; clock: string | null; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="report-section space-y-4 border-t border-rule pt-6">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 id={id} className="text-xl font-semibold text-ink">
          {title}
        </h2>
        {clock ? <p className="text-xs text-ink-muted">{clock}</p> : null}
      </div>
      {children}
    </section>
  )
}

/** A bar as long as `value` is against the column's largest; an SVG rect, which prints with the browser's default settings. */
export function Bar({ value, max }: { value: number | null; max: number }) {
  if (value === null || max <= 0) return null
  return (
    <svg aria-hidden="true" viewBox="0 0 100 1" preserveAspectRatio="none" className="mt-1 block h-1.5 w-full">
      <rect width={Math.max(2, (value / max) * 100)} height="1" className="fill-chart-bar" />
    </svg>
  )
}
