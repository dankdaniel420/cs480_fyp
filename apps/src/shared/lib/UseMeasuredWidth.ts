import { useLayoutEffect, useState } from 'react'
import { usableWidth } from './ChartSize'

/**
 * The width in px of the element the returned ref is attached to, kept current as it resizes; a default until the
 * first measure. A callback ref, so a chart that mounts its box later (after loading) is measured then.
 */
export function useMeasuredWidth() {
  const [el, setEl] = useState<HTMLDivElement | null>(null)
  const [measured, setMeasured] = useState<number | null>(null)
  useLayoutEffect(() => {
    // Observing fires once at once, before the first paint, so there is no separate first read.
    if (!el) return
    const observer = new ResizeObserver(() => setMeasured(el.clientWidth))
    observer.observe(el)
    return () => observer.disconnect()
  }, [el])
  return [setEl, usableWidth(measured)] as const
}
