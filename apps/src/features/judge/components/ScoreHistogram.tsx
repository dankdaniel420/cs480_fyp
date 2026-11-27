import { useId, useState } from 'react'
import { CHAR_PX, chartHeight, evenStep } from '../../../shared/lib/ChartSize'
import { useMeasuredWidth } from '../../../shared/lib/UseMeasuredWidth'
import { Button } from '../../../shared/ui/Button'
import { placeLabels, placeValues } from '../ChartLabels'
import { between, CLASS_LABEL, CLASSES, countAxis, groups, type ScoreHistogram as Histogram, type TruthClass } from '../WhatIf'

const bounds = { top: 56, right: 16, bottom: 44, left: 40 }
// Two rows of line labels sit above BAND; the bars' value labels start below it (a bar's label is at most 17 above the plot).
const BAND_ROWS = [14, 30] as const
const BAND = 38

// Bottom to top. Each class has its own texture as well as its own place in the stack, so colour carries nothing alone.
const STACK: TruthClass[] = ['real', 'false_alarm', 'breach_followed', 'unknown']

/** The fill of one class: a solid, a diagonal hatch, dots, or the beige bar. Patterns are defined once per chart. */
function Defs({ id }: { id: string }) {
  return (
    <defs>
      <pattern id={`${id}-false_alarm`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="6" height="6" className="fill-canvas" />
        <line x1="0" y1="0" x2="0" y2="6" className="stroke-ink" strokeWidth="2" />
      </pattern>
      <pattern id={`${id}-breach_followed`} width="5" height="5" patternUnits="userSpaceOnUse">
        <rect width="5" height="5" className="fill-canvas" />
        <circle cx="2.5" cy="2.5" r="1" className="fill-ink" />
      </pattern>
    </defs>
  )
}

function Swatch({ id, kind }: { id: string; kind: TruthClass }) {
  return (
    <svg width="16" height="12" aria-hidden="true" className="shrink-0">
      <Fill id={id} kind={kind} x={0.5} y={0.5} w={15} h={11} />
    </svg>
  )
}

function Fill({ id, kind, x, y, w, h }: { id: string; kind: TruthClass; x: number; y: number; w: number; h: number }) {
  const fill = kind === 'real' ? 'fill-ink' : kind === 'unknown' ? 'fill-chart-bar' : undefined
  return (
    <rect
      x={x} y={y} width={w} height={h}
      fill={fill ? undefined : `url(#${id}-${kind})`}
      className={`${fill ?? ''} ${kind === 'unknown' ? 'stroke-ink-muted' : 'stroke-ink'}`}
      strokeWidth="1"
    />
  )
}

/**
 * Incidents by peak score in groups of 0.05, stacked by truth class, with the confirm line and, when asked, a candidate.
 * Counts, never percentages: a window with one label must look like a window with one label.
 */
export function ScoreHistogram({ histogram, candidate }: { histogram: Histogram; candidate: number | null }) {
  const id = useId().replace(/:/g, '')
  const [asTable, setAsTable] = useState(false)
  // Drawn in real pixels at the container's width, so the 12 px text is 12 px; the height grows with the width.
  const [box, width] = useMeasuredWidth()
  const height = chartHeight(width, 0.26, 268, 360)
  const all = groups(histogram.bins)
  const axis = countAxis(Math.max(...all.map((g) => g.total)))
  const plotW = width - bounds.left - bounds.right
  const plotH = height - bounds.top - bounds.bottom
  const slot = plotW / all.length
  const barW = slot * 0.6
  const xOf = (score: number) => bounds.left + score * plotW
  const yOf = (count: number) => bounds.top + (1 - count / axis.max) * plotH
  const tickStep = evenStep(10, plotW / 10, 3 * CHAR_PX)
  const totals = between(histogram.bins, 0, 100)
  const current = histogram.current
  const equal = candidate !== null && Math.round(candidate * 100) === Math.round(current * 100)
  const showCandidate = candidate !== null && !equal
  // The line labels live in a band above the plot (rows at BAND_ROWS), so they never share space with a bar's value.
  const lineLabels = placeLabels({
    confirm: { x: xOf(current), value: current.toFixed(2) },
    candidate: candidate === null ? null : { x: xOf(candidate), value: candidate.toFixed(2) },
    min: 0,
    max: width,
  })
  const values = placeValues(
    all.flatMap((g, i) => (g.total > 0 ? [{ x: bounds.left + i * slot + slot / 2, y: yOf(g.total) - 5, text: String(g.total) }] : [])),
    width,
  )
  // Text that a line or a bar runs behind gets a ground-coloured halo, so nothing is struck through.
  const halo = { paintOrder: 'stroke', strokeWidth: 3, strokeLinejoin: 'round' } as const

  return (
    <div>
      <p className="text-xs text-ink-muted">Incidents in each 0.05 step of peak score</p>
      <div ref={box} className="mt-2 w-full min-w-0">
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="block h-auto max-w-full" role="img" aria-label={`Histogram of ${histogram.incidents} incidents by peak score, stacked by label. The confirm line is at ${current.toFixed(2)}${showCandidate ? ` and the candidate at ${candidate.toFixed(2)}` : equal ? ', and the candidate is the same' : ''}.`}>
          <Defs id={id} />
          {axis.ticks.map((tick) => (
            <g key={tick}>
              <line x1={bounds.left} x2={bounds.left + plotW} y1={yOf(tick)} y2={yOf(tick)} className={tick === 0 ? 'stroke-ink' : 'stroke-rule'} strokeWidth="1" />
              <text x={bounds.left - 8} y={yOf(tick) + 4} textAnchor="end" className="fill-ink-muted text-xs">{tick}</text>
            </g>
          ))}
          {Array.from({ length: 11 }, (_, i) => i).filter((i) => i % tickStep === 0 || i === 10).map((i) => (
            <text key={i} x={xOf(i / 10)} y={height - 24} textAnchor={i === 0 ? 'start' : i === 10 ? 'end' : 'middle'} className="fill-ink-muted text-xs">{(i / 10).toFixed(1)}</text>
          ))}
          <text x={bounds.left + plotW} y={height - 6} textAnchor="end" className="fill-ink-muted text-xs">Peak score</text>

          {all.map((g, i) => {
            if (g.total === 0) return null
            const x = bounds.left + i * slot + (slot - barW) / 2
            let base = 0
            return (
              <g key={g.from}>
                {STACK.map((kind) => {
                  const count = g.counts[kind]
                  if (count === 0) return null
                  const from = base
                  base += count
                  return <Fill key={kind} id={id} kind={kind} x={x} y={yOf(base)} w={barW} h={yOf(from) - yOf(base)} />
                })}
              </g>
            )
          })}

          {/* The lines start at the bottom of the label band and run down through the plot. */}
          <line x1={xOf(current)} x2={xOf(current)} y1={BAND} y2={bounds.top + plotH} className="stroke-warning" strokeWidth="1.5" strokeDasharray="1 3" />
          {showCandidate ? <line x1={xOf(candidate)} x2={xOf(candidate)} y1={BAND} y2={bounds.top + plotH} className="stroke-chart-highlight" strokeWidth="2" /> : null}

          {values.map((v) => (
            <text key={v.x} x={v.x} y={v.y} textAnchor="middle" className="fill-ink stroke-canvas text-xs font-semibold" style={halo}>{v.text}</text>
          ))}

          {histogram.incidents === 0 ? (
            <text x={bounds.left + plotW / 2} y={bounds.top + plotH / 2} textAnchor="middle" className="fill-ink-muted stroke-canvas text-sm" style={halo}>{plotW >= 440 ? 'No incidents with a stored score in the last 28 days.' : 'No scored incidents in 28 days.'}</text>
          ) : null}

          {lineLabels.map((label) => (
            <text key={label.tone} x={label.left} y={BAND_ROWS[label.row]} className={label.tone === 'confirm' ? 'fill-warning text-xs' : 'fill-red-ink text-xs font-semibold'}>{label.text}</text>
          ))}
        </svg>
      </div>

      <ul className="mt-2 flex flex-wrap gap-x-6 gap-y-2 text-sm" aria-label="Legend, with the count of each">
        {CLASSES.map((kind) => (
          <li key={kind} className="flex items-center gap-2">
            <Swatch id={id} kind={kind} />
            <span className="text-ink-muted">{CLASS_LABEL[kind]}</span>
            <span className="font-semibold tabular-nums text-ink">{totals[kind]}</span>
          </li>
        ))}
      </ul>

      <Button variant="ghost" size="sm" className="mt-2" aria-expanded={asTable} onClick={() => setAsTable((open) => !open)}>
        {asTable ? 'Hide table' : 'View as table'}
      </Button>
      {asTable ? (
        <div className="mt-2 overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">Incidents by peak score band and label</caption>
            <thead>
              <tr>
                <th>Peak score</th>
                {CLASSES.map((kind) => <th key={kind} className="text-right">{CLASS_LABEL[kind]}</th>)}
                <th className="text-right">All</th>
              </tr>
            </thead>
            <tbody>
              {all.filter((g) => g.total > 0).map((g) => (
                <tr key={g.from}>
                  <td className="font-semibold">{(g.from / 100).toFixed(2)} – {(g.to / 100).toFixed(2)}</td>
                  {CLASSES.map((kind) => <td key={kind} className="text-right">{g.counts[kind]}</td>)}
                  <td className="text-right font-semibold">{g.total}</td>
                </tr>
              ))}
              {histogram.incidents === 0 ? <tr><td colSpan={6} className="text-ink-muted">—</td></tr> : null}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  )
}
