import { ArrowDown } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '../lib/Utils'

const tones = {
  critical: { block: 'bg-critical-surface before:bg-critical', value: 'text-critical' },
  warning: { block: 'bg-warning-surface before:bg-warning', value: 'text-warning' },
}

/**
 * Headline number: accent bar, label, light 40px value, one detail line. No card.
 * Calm numbers get a grey bar; a `tone` marks the one that needs action with a
 * tinted ground and coloured bar and value, so a problem never looks like a count.
 * `href` (an in-page anchor such as `#active-alerts`) makes the whole block a link
 * to the list behind the number.
 */
export function StatBlock({ label, value, detail, tone, href }: { label: string; value: ReactNode; detail?: ReactNode; tone?: keyof typeof tones; href?: string }) {
  // Same padding toned or not, so labels and values line up across the row.
  const block = cn('relative block py-3 pr-3 pl-4 before:absolute before:inset-y-0 before:left-0 before:w-[3px]', tone ? tones[tone].block : 'before:bg-line')
  const body = (
    <>
      <p className={cn('flex items-center gap-1 text-ink-muted', href && 'group-hover:text-ink group-hover:underline')}>
        {label}
        {href ? <ArrowDown aria-hidden="true" size={16} strokeWidth={1.5} /> : null}
      </p>
      <p className={cn('mt-3 text-[40px] leading-[48px] font-light tabular-nums print:text-[28px] print:leading-8', tone ? tones[tone].value : 'text-ink')}>{value}</p>
      {detail ? <div className={cn('mt-1 text-xs', tone ? 'font-semibold text-ink' : 'text-ink-muted')}>{detail}</div> : null}
    </>
  )

  if (!href) return <article className={block}>{body}</article>

  return (
    <a
      className={cn(
        block,
        'group cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring',
        // A calm block takes the panel hover; a toned one keeps its tint so the problem still reads as one.
        !tone && 'hover:bg-panel',
      )}
      href={href}
    >
      {body}
    </a>
  )
}
