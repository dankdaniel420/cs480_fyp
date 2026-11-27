import { ChevronDown } from 'lucide-react'
import { Collapsible } from 'radix-ui'
import type { ReactNode } from 'react'

/**
 * Detail kept out of the way: closed on load, a whole-row trigger with a chevron, a `rule` above (the design
 * system's Collapsible). A closed one does not print, trigger and all, so the page does not grow; an open one does.
 */
export function Disclosure({ id, summary, children }: { id?: string; summary: string; children: ReactNode }) {
  return (
    <Collapsible.Root id={id} className="group border-t border-rule data-[state=closed]:print:hidden">
      <Collapsible.Trigger className="flex w-full cursor-pointer items-center justify-between py-3 text-left text-sm font-semibold text-ink-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring">
        {summary}
        <ChevronDown className="size-4 group-data-[state=open]:rotate-180" strokeWidth={1.5} aria-hidden="true" />
      </Collapsible.Trigger>
      <Collapsible.Content className="pb-4">{children}</Collapsible.Content>
    </Collapsible.Root>
  )
}
