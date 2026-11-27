import { Check, ChevronDown, Search } from 'lucide-react'
import * as Popover from 'radix-ui/popover'
import { type KeyboardEvent, useId, useState } from 'react'
import { cn } from '../lib/Utils'
import type { SelectOption } from './Select'

type SearchSelectProps = {
  value: string
  options: SelectOption[]
  onChange: (value: string) => void
  label: string
  id?: string
  placeholder?: string
  className?: string
}

/** A `Select` for long lists: type to filter, scroll the rest. */
export function SearchSelect({ value, options, onChange, label, id, placeholder, className }: SearchSelectProps) {
  const listId = useId()
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const needle = query.trim().toLowerCase()
  const shown = needle ? options.filter((option) => option.label.toLowerCase().includes(needle)) : options
  const selected = options.find((option) => option.value === value)

  function openChange(next: boolean) {
    setOpen(next)
    setQuery('')
    setActive(Math.max(0, options.findIndex((option) => option.value === value)))
  }

  function pick(option: SelectOption) {
    onChange(option.value)
    setOpen(false)
  }

  function move(to: number) {
    const next = Math.min(Math.max(to, 0), shown.length - 1)
    setActive(next)
    document.getElementById(`${listId}-${next}`)?.scrollIntoView({ block: 'nearest' })
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown') move(active + 1)
    else if (event.key === 'ArrowUp') move(active - 1)
    else if (event.key === 'Home') move(0)
    else if (event.key === 'End') move(shown.length - 1)
    else if (event.key === 'Enter' && shown[active]) pick(shown[active])
    else return
    event.preventDefault()
  }

  return (
    <Popover.Root open={open} onOpenChange={openChange}>
      <Popover.Trigger
        id={id}
        aria-label={label}
        className={cn(
          'flex h-10 w-full cursor-pointer items-center justify-between gap-3 whitespace-nowrap rounded-sm border border-line bg-surface px-3 text-left text-sm text-ink hover:bg-panel focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring',
          className,
        )}
      >
        <span className={cn('truncate', !selected && 'text-ink-muted')}>{selected?.label ?? placeholder}</span>
        <ChevronDown aria-hidden="true" size={16} strokeWidth={1.5} className="shrink-0 text-ink-muted" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="start" sideOffset={6} className="z-50 w-[var(--radix-popover-trigger-width)] rounded-sm border border-rule bg-surface">
          <div className="flex items-center gap-2 border-b border-rule px-3">
            <Search aria-hidden="true" size={16} strokeWidth={1.5} className="shrink-0 text-ink-muted" />
            <input
              role="combobox"
              aria-label={`Search ${label.toLowerCase()}`}
              aria-expanded="true"
              aria-controls={listId}
              aria-activedescendant={shown[active] ? `${listId}-${active}` : undefined}
              className="h-10 w-full bg-transparent text-sm text-ink outline-none placeholder:text-ink-muted"
              placeholder="Search"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value)
                setActive(0)
              }}
              onKeyDown={onKeyDown}
            />
          </div>
          <ul id={listId} role="listbox" aria-label={label} className="max-h-64 overflow-y-auto p-1">
            {shown.map((option, index) => (
              <li
                key={option.value}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={option.value === value}
                onPointerMove={() => setActive(index)}
                onClick={() => pick(option)}
                className={cn(
                  'relative flex h-9 cursor-pointer select-none items-center truncate rounded-sm py-2 pl-3 pr-9 text-sm text-ink',
                  index === active && 'bg-panel',
                  option.value === value && 'font-semibold text-red-ink',
                )}
              >
                {option.label}
                {option.value === value ? <Check aria-hidden="true" size={15} className="absolute right-3" /> : null}
              </li>
            ))}
            {shown.length === 0 ? <li className="px-3 py-2 text-sm text-ink-muted">No matches</li> : null}
          </ul>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
