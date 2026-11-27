import type { ReactNode } from 'react'
import { cn } from '../lib/Utils'

export type StatusTone = 'critical' | 'warning' | 'positive' | 'info' | 'neutral'

const marker: Record<StatusTone, string> = {
  critical: 'before:bg-critical',
  warning: 'before:bg-warning',
  positive: 'before:bg-positive',
  info: 'before:bg-info',
  neutral: 'before:bg-ink-subtle',
}

/** A word of status led by an 8px square marker; the word carries the meaning, the colour only reinforces it. */
export function StatusBadge({ tone, children, className }: { tone: StatusTone; children: ReactNode; className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-semibold text-ink before:size-2 before:shrink-0 before:content-[""]', marker[tone], className)}>
      {children}
    </span>
  )
}
