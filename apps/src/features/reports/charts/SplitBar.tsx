import { MIN_SAMPLE } from '../Headline'
import { type Part, type PartStyle, splitRects } from './Scale'

/** Marks: the part the title counts is `chart-highlight`, the rest `chart-bar`, a count not yet known an outline. */
const markClass: Record<PartStyle, string> = {
  highlight: 'fill-chart-highlight',
  bar: 'fill-chart-bar',
  hollow: 'fill-none stroke-line',
}

/** A part and what clicking its legend entry does, if anything. */
export type SplitPart = Part & { onClick?: () => void }

const focus = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring'

/**
 * One horizontal bar cut into labelled parts. The marks are SVG rects on an x axis counted in items, so they print
 * with the browser's default settings; the legend under them is text. `scaleMax` is the item count the full width
 * stands for: bars that are compared pass the same one. With `legend` off (a bar inside a table cell) the bar is
 * decoration and the row's own cells say the numbers.
 */
export function SplitBar({ parts, scaleMax, summary, legend = true }: { parts: SplitPart[]; scaleMax?: number; summary: string; legend?: boolean }) {
  const total = parts.reduce((sum, part) => sum + part.count, 0)
  const scale = Math.max(1, scaleMax ?? total)
  const rects = splitRects(parts, scale, MIN_SAMPLE)
  return (
    <div className="space-y-2">
      <svg
        viewBox={`0 0 ${scale} 1`}
        preserveAspectRatio="none"
        className="h-3 w-full overflow-visible"
        {...(legend ? { role: 'img', 'aria-label': summary } : { 'aria-hidden': true })}
      >
        {total === 0 ? <rect x="0" y="0" width={scale} height="1" className="fill-none stroke-rule" vectorEffect="non-scaling-stroke" /> : null}
        {rects.map((rect) => (
          <rect key={rect.key} x={rect.x} y="0" width={rect.width} height="1" className={markClass[rect.style]} vectorEffect="non-scaling-stroke" />
        ))}
      </svg>
      {legend ? (
        <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
          {parts.map((part) => {
            const text = (
              <>
                {part.label} <span className="font-semibold tabular-nums">{part.count}</span>
              </>
            )
            return (
              <li key={part.key} className="flex items-center gap-2">
                <svg viewBox="0 0 8 8" className="size-2 shrink-0 overflow-visible" aria-hidden="true">
                  <rect width="8" height="8" className={markClass[part.style]} vectorEffect="non-scaling-stroke" />
                </svg>
                {part.onClick ? (
                  <button type="button" className={`cursor-pointer hover:underline ${focus}`} onClick={part.onClick}>
                    {text}
                  </button>
                ) : (
                  <span>{text}</span>
                )}
              </li>
            )
          })}
        </ul>
      ) : null}
    </div>
  )
}
