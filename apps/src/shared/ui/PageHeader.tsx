import type { ReactNode } from 'react'

type PageHeaderProps = {
  /** The sidebar section, shown as a label line above the title. */
  section: string
  title: ReactNode
  /** One or two sentences on what the page is for. */
  description?: ReactNode
  /** Freshness or counts, e.g. "Updated 2 min ago · 3 open". */
  meta?: ReactNode
  /** Secondary actions first, the one primary last. */
  actions?: ReactNode
}

export function PageHeader({ section, title, description, meta, actions }: PageHeaderProps) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-6 border-b border-rule pb-6">
      <div className="min-w-0">
        <p className="eyebrow">{section}</p>
        <h1 className="mt-1 text-[26px] leading-8 font-bold text-ink">{title}</h1>
        {description ? <div className="mt-2 max-w-2xl text-ink-muted">{description}</div> : null}
        {meta ? <div className="mt-1 text-xs text-ink-muted">{meta}</div> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  )
}
