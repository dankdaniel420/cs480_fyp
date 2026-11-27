import { CircleAlert, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'

const tones = {
  critical: { ground: 'bg-critical-surface', text: 'text-critical', Icon: CircleAlert },
  warning: { ground: 'bg-warning-surface', text: 'text-warning', Icon: TriangleAlert },
}

/** What needs action on this page, above everything else: tinted ground, icon, a title that says it, optional detail and action. */
export function Banner({ tone, title, children, action, label }: { tone: keyof typeof tones; title: ReactNode; children?: ReactNode; action?: ReactNode; label: string }) {
  const { ground, text, Icon } = tones[tone]
  return (
    <section className={`flex flex-wrap items-start gap-3 p-4 ${ground}`} role="status" aria-label={label}>
      <Icon aria-hidden="true" className={`mt-0.5 shrink-0 ${text}`} size={20} strokeWidth={1.5} />
      <div className="min-w-0 flex-1">
        <p className={`text-base font-semibold ${text}`}>{title}</p>
        {children ? <div className="mt-1 text-ink-muted">{children}</div> : null}
      </div>
      {action ? <div className="self-center">{action}</div> : null}
    </section>
  )
}
