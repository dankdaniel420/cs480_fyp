import { useLayoutEffect, useRef, useState } from 'react'
import { type Column, columnHeights, compactCell, thinLabels } from './Scale'

/** A line of numbers under the columns, with its header in the first cell. */
export type Row = { header: string; cells: string[] }

/** A column that stands apart from the next: a rule and a second gap after it. */
const GAP_AFTER = 'mr-2 border-r border-rule'

/** Height of the bars' area in px; the value above each bar sits over it. */
const PLOT = 104
/** The canvas-coloured gap between a column's highlighted part and the rest, in px. */
const GAP_PX = 2
/** The row-header column, in px (4.5rem at 16px). */
const HEADER_PX = 72

/**
 * One column per period. Marks are SVG rects in a data-unit viewBox, so they print with the browser's default
 * settings; every value, label and number row is HTML text at a fixed size. No y axis and no gridlines: each
 * column carries its value. A column with no data (`null`) shows "—" and no bar; a zero shows "0" and no bar.
 */
export function ColumnChart({ columns, dateLabels = false, labelHeader, rows = [], summary }: { columns: Column[]; dateLabels?: boolean; labelHeader?: string; rows?: Row[]; summary: string }) {
  // The chart's own width decides how much its labels can carry, wherever it sits on the page.
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState<number | null>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    setWidth(el.clientWidth)
    const observer = new ResizeObserver(() => setWidth(el.clientWidth))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  const pitch = width === null ? Infinity : (width - HEADER_PX) / columns.length
  const labels = dateLabels ? thinLabels(columns.map((column) => column.label), pitch) : null
  const { max, heights } = columnHeights(columns.map((column) => column.value))
  const grid = { gridTemplateColumns: `4.5rem repeat(${columns.length}, minmax(0, 1fr))` }
  const gap = (GAP_PX * max) / PLOT
  return (
    <div ref={ref} className="grid gap-x-1 text-xs" style={grid}>
      <div role="img" aria-label={summary} className="col-span-full grid grid-cols-subgrid items-end gap-x-1">
        <span />
        {columns.map((column, index) => {
          const height = heights[index]
          const value = column.value
          const lit = column.highlighted ?? 0
          return (
            <div key={column.key} className={`flex flex-col items-stretch justify-end ${column.gapAfter ? GAP_AFTER : ''}`} style={{ height: PLOT + 16 }}>
              <span className="text-center font-semibold tabular-nums text-ink">{value === null ? '—' : value}</span>
              {value && height ? (
                  <svg viewBox={`0 0 1 ${value}`} preserveAspectRatio="none" className="w-full" style={{ height: height * PLOT }} aria-hidden="true">
                    {lit > 0 ? <rect x="0" y={value - lit} width="1" height={lit} className="fill-chart-highlight" /> : null}
                    {value - lit > 0 ? <rect x="0" y="0" width="1" height={Math.max(0, value - lit - (lit > 0 ? gap : 0))} className="fill-chart-bar" /> : null}
                  </svg>
                ) : null}
            </div>
          )
        })}
      </div>
      <div className="col-span-full grid grid-cols-subgrid gap-x-1 border-t border-ink pt-1">
        <span className="text-ink-muted">{labelHeader}</span>
        {columns.map((column, index) => (
          <span key={column.key} className={`text-center ${column.gapAfter ? GAP_AFTER : ''} ${column.strong ? 'font-semibold text-ink' : 'text-ink-muted'}`}>
            {labels ? (
              labels[index] && (
                <>
                  <span className="block">{labels[index].day}</span>
                  <span className="block">{labels[index].month ?? ' '}</span>
                </>
              )
            ) : (
              column.label
            )}
          </span>
        ))}
      </div>
      {rows.map((row) => (
        <div key={row.header} className="col-span-full grid grid-cols-subgrid gap-x-1 pt-1">
          <span className="text-ink-muted">{row.header}</span>
          {row.cells.map((cell, index) => (
            <span key={columns[index].key} className="text-center tabular-nums whitespace-pre-line text-ink">
              {compactCell(cell, pitch)}
            </span>
          ))}
        </div>
      ))}
    </div>
  )
}
