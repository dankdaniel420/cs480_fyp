import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router-dom'

export type BreadcrumbItem = {
  label: string
  href?: string
}

export function Breadcrumb({ items }: { items: BreadcrumbItem[] }) {
  return (
    <nav aria-label="Breadcrumb">
      <ol className="flex items-center gap-1.5 text-sm">
        {items.map((item, index) => {
          const isCurrent = index === items.length - 1
          return (
            <li className="flex items-center gap-1.5" key={`${item.label}-${index}`}>
              {index > 0 && <ChevronRight aria-hidden="true" className="text-ink-subtle" size={14} strokeWidth={1.5} />}
              {item.href && !isCurrent ? (
                <Link className="cursor-pointer text-ink-muted hover:text-ink hover:underline" to={item.href}>{item.label}</Link>
              ) : (
                <span aria-current={isCurrent ? 'page' : undefined} className="font-semibold text-ink">{item.label}</span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
