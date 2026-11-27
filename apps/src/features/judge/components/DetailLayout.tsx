import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

// The building blocks of the incident and verdict pages.

/** `id` makes the panel a target other controls can scroll and move focus to. */
export function Panel({ title, eyebrow, children, label, id }: { title: string; eyebrow: string; children: ReactNode; label?: string; id?: string }) {
  return (
    <section id={id} tabIndex={id ? -1 : undefined} className="scroll-mt-20 border-t border-rule pt-6 outline-none" aria-label={label ?? title}>
      <p className="eyebrow">{eyebrow}</p>
      <h2 className="mt-1 text-base font-semibold text-ink">{title}</h2>
      <div className="mt-4">{children}</div>
    </section>
  )
}

/**
 * `clock` names which clock a time is on: alerts are stamped with today's
 * wall clock, readings with the (possibly replayed) data's own.
 */
export function Fact({ term, children, clock }: { term: string; children: ReactNode; clock?: 'alert' | 'data' }) {
  return (
    <>
      <dt className="border-b border-rule py-2 text-ink-muted">{term}</dt>
      <dd className="border-b border-rule py-2 text-ink">
        {children}
        {clock ? <span className="text-ink-muted"> · {clock} time</span> : null}
      </dd>
    </>
  )
}

/** Back to the incidents list. */
export function BackLink() {
  return (
    <Link className="inline-flex items-center gap-1.5 text-sm text-ink-muted hover:text-ink" to="/judge">
      <ArrowLeft aria-hidden="true" size={15} strokeWidth={1.5} />
      All incidents
    </Link>
  )
}
