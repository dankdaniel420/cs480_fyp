import { Calendar, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react'
import * as Popover from 'radix-ui/popover'
import { type KeyboardEvent, useEffect, useRef, useState } from 'react'
import { addDays, addMonths, formatDate, formatMonth, formatRange, isoDate, isSameDay, monthGrid, parseIso } from '../lib/Calendar'
import { cn } from '../lib/Utils'
import { Button } from './Button'

/** A quick range ending today: `days` = 1 means yesterday to today. */
/** `days` whole days ending today, inclusive: Last 7 days on 8 Nov is 2–8 Nov. */
export type DatePreset = { label: string; days: number }
export type DateRange = { from: string; to: string }

const DEFAULT_PRESETS: DatePreset[] = [
  { label: 'Last 24 hours', days: 2 }, // yesterday and today: whole days only
  { label: 'Last 7 days', days: 7 },
  { label: 'Last 30 days', days: 30 },
]

const presetStart = (end: Date, preset: DatePreset) => addDays(end, -(preset.days - 1))

type Common = { label: string; presets?: DatePreset[]; min?: string; max?: string; compact?: boolean; className?: string }
type DatePickerProps =
  | (Common & { mode: 'single'; value: string; onChange: (value: string) => void })
  | (Common & { mode: 'range'; value: DateRange; onChange: (value: DateRange) => void })

const WEEKDAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

function dayClass(state: { edge: boolean; between: boolean; today: boolean; outside: boolean; disabled: boolean }) {
  return cn(
    'flex size-9 items-center justify-center text-sm tabular-nums focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring',
    state.disabled ? 'cursor-not-allowed text-ink-subtle opacity-45' : 'cursor-pointer',
    state.edge ? 'bg-ink text-on-ink' : state.between ? 'bg-panel text-ink' : state.outside ? 'text-ink-subtle' : 'text-ink',
    !state.edge && !state.disabled && 'hover:bg-panel',
    state.today && 'outline outline-1 -outline-offset-1 outline-ink',
  )
}

/** A single date or a date range from presets or a month grid, in a Radix Popover. Values are `YYYY-MM-DD`. */
export function DatePicker(props: DatePickerProps) {
  const { label, mode, min, max, compact, className } = props
  const presets = mode === 'range' ? (props.presets ?? DEFAULT_PRESETS) : []
  const today = new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate())
  const minDate = min ? parseIso(min) : null
  const maxDate = max ? parseIso(max) : null
  const clamp = (d: Date) => (maxDate && d > maxDate ? maxDate : minDate && d < minDate ? minDate : d)

  const committed = mode === 'range' ? { start: props.value.from, end: props.value.to } : { start: props.value, end: props.value }
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<{ start: Date | null; end: Date | null }>({ start: null, end: null })
  const [cursor, setCursor] = useState(today)
  const gridRef = useRef<HTMLDivElement>(null)
  const moved = useRef(false)

  function onOpenChange(next: boolean) {
    if (next) {
      const start = committed.start ? parseIso(committed.start) : null
      setDraft({ start, end: committed.end ? parseIso(committed.end) : null })
      setCursor(clamp(start ?? today))
    }
    setOpen(next)
  }

  useEffect(() => {
    if (!moved.current) return
    moved.current = false
    gridRef.current?.querySelector<HTMLElement>('[data-cursor="true"]')?.focus()
  }, [cursor])

  function pick(day: Date) {
    if (mode === 'single' || !draft.start || draft.end) return setDraft({ start: day, end: mode === 'single' ? day : null })
    setDraft(day < draft.start ? { start: day, end: draft.start } : { start: draft.start, end: day })
  }

  function onKeyDown(event: KeyboardEvent) {
    const step: Record<string, () => Date> = {
      ArrowLeft: () => addDays(cursor, -1),
      ArrowRight: () => addDays(cursor, 1),
      ArrowUp: () => addDays(cursor, -7),
      ArrowDown: () => addDays(cursor, 7),
      PageUp: () => addMonths(cursor, -1),
      PageDown: () => addMonths(cursor, 1),
    }
    if (step[event.key]) {
      event.preventDefault()
      moved.current = true
      setCursor(clamp(step[event.key]()))
    }
  }

  function apply() {
    if (!draft.start) return
    const end = draft.end ?? draft.start
    if (props.mode === 'single') props.onChange(isoDate(draft.start))
    else props.onChange({ from: isoDate(draft.start), to: isoDate(end) })
    setOpen(false)
  }

  const activePreset = presets.find((p) => {
    if (!draft.start || !draft.end) return false
    const end = clamp(today)
    return isSameDay(draft.end, end) && isSameDay(draft.start, presetStart(end, p))
  })
  const customActive = presets.length > 0 && !activePreset

  const text = committed.start
    ? mode === 'range' && committed.end ? formatRange(parseIso(committed.start), parseIso(committed.end)) : formatDate(parseIso(committed.start))
    : 'Any date'
  const month = cursor.getMonth()
  const monthIsDisabled = (delta: number) => {
    const target = addMonths(cursor, delta)
    return (delta > 0 && maxDate !== null && new Date(target.getFullYear(), target.getMonth(), 1) > maxDate) ||
      (delta < 0 && minDate !== null && new Date(target.getFullYear(), target.getMonth() + 1, 0) < minDate)
  }

  return (
    <div className={className}>
      <span className={cn('mb-1 block', compact ? 'text-xs text-ink-muted' : 'eyebrow mb-2')}>{label}</span>
      <Popover.Root open={open} onOpenChange={onOpenChange}>
        <Popover.Trigger
          aria-label={`${label}: ${text}`}
          className={cn(
            'flex w-full cursor-pointer items-center gap-2 whitespace-nowrap rounded-sm border border-line bg-surface px-3 text-left text-sm text-ink hover:bg-panel focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring',
            compact ? 'h-8' : 'h-10',
          )}
        >
          <Calendar aria-hidden="true" size={16} className="shrink-0 text-ink-muted" />
          <span className="flex-1 truncate tabular-nums">{text}</span>
          <ChevronDown aria-hidden="true" size={16} className="shrink-0 text-ink-muted" />
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content align="start" sideOffset={6} className="z-50 flex rounded-sm border border-rule bg-surface">
            {presets.length > 0 ? (
              <ul className="w-40 space-y-1 border-r border-rule p-3">
                {presets.map((p) => (
                  <li key={p.label}>
                    <button
                      type="button"
                      onClick={() => {
                        const end = clamp(today)
                        setDraft({ start: presetStart(end, p), end })
                        setCursor(end)
                      }}
                      className={cn('h-9 w-full cursor-pointer rounded-sm px-3 text-left text-sm hover:bg-panel focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring', p === activePreset ? 'font-semibold text-red-ink' : 'text-ink')}
                    >
                      {p.label}
                    </button>
                  </li>
                ))}
                <li>
                  <button
                    type="button"
                    onClick={() => setDraft({ start: null, end: null })}
                    className={cn('h-9 w-full cursor-pointer rounded-sm px-3 text-left text-sm hover:bg-panel focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring', customActive ? 'font-semibold text-red-ink' : 'text-ink')}
                  >
                    Custom range
                  </button>
                </li>
              </ul>
            ) : null}
            <div className="p-3">
              <div className="mb-2 flex items-center justify-between">
                <Button type="button" variant="ghost" size="sm" aria-label="Previous month" disabled={monthIsDisabled(-1)} onClick={() => setCursor(clamp(addMonths(cursor, -1)))}><ChevronLeft aria-hidden="true" size={16} /></Button>
                <span className="text-sm font-semibold text-ink" aria-live="polite">{formatMonth(cursor)}</span>
                <Button type="button" variant="ghost" size="sm" aria-label="Next month" disabled={monthIsDisabled(1)} onClick={() => setCursor(clamp(addMonths(cursor, 1)))}><ChevronRight aria-hidden="true" size={16} /></Button>
              </div>
              <div role="grid" aria-label={formatMonth(cursor)} ref={gridRef} onKeyDown={onKeyDown} className="grid grid-cols-7">
                {WEEKDAYS.map((d) => (
                  <span key={d} role="columnheader" className="flex size-9 items-center justify-center text-xs text-ink-muted">{d}</span>
                ))}
                {monthGrid(cursor.getFullYear(), month).map((day) => {
                  const disabled = (maxDate !== null && day > maxDate) || (minDate !== null && day < minDate)
                  const isStart = draft.start !== null && isSameDay(day, draft.start)
                  const isEnd = draft.end !== null && isSameDay(day, draft.end)
                  const isCursor = isSameDay(day, cursor)
                  return (
                    <button
                      key={isoDate(day)}
                      type="button"
                      role="gridcell"
                      aria-selected={isStart || isEnd}
                      aria-disabled={disabled}
                      aria-label={formatDate(day)}
                      data-cursor={isCursor}
                      tabIndex={isCursor ? 0 : -1}
                      onClick={() => !disabled && (setCursor(day), pick(day))}
                      className={dayClass({
                        edge: isStart || isEnd,
                        between: draft.start !== null && draft.end !== null && day > draft.start && day < draft.end,
                        today: isSameDay(day, today),
                        outside: day.getMonth() !== month,
                        disabled,
                      })}
                    >
                      {day.getDate()}
                    </button>
                  )
                })}
              </div>
              <div className="mt-3 flex justify-end gap-2">
                <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
                <Button type="button" disabled={!draft.start} onClick={apply}>Apply</Button>
              </div>
            </div>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
    </div>
  )
}
