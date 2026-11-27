import { Check, ChevronDown } from 'lucide-react'
import * as RadixSelect from 'radix-ui/select'
import { cn } from '../lib/Utils'

export type SelectOption = { value: string; label: string }

type SelectProps = {
  value: string
  options: SelectOption[]
  onChange: (value: string) => void
  label: string
  id?: string
  disabled?: boolean
  className?: string
}

/** A labelled single-choice dropdown on Radix Select. */
export function Select({ value, options, onChange, label, id, disabled, className }: SelectProps) {
  return (
    <RadixSelect.Root value={value} onValueChange={onChange} disabled={disabled}>
      <RadixSelect.Trigger
        id={id}
        aria-label={label}
        className={cn(
          'flex h-10 w-full cursor-pointer items-center justify-between gap-3 whitespace-nowrap rounded-sm [&>span]:truncate border border-line bg-surface px-3 text-left text-sm text-ink hover:bg-panel focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring disabled:cursor-not-allowed disabled:opacity-50',
          className,
        )}
      >
        <RadixSelect.Value />
        <RadixSelect.Icon className="shrink-0 text-ink-muted"><ChevronDown aria-hidden="true" size={16} /></RadixSelect.Icon>
      </RadixSelect.Trigger>
      <RadixSelect.Portal>
        <RadixSelect.Content position="popper" sideOffset={6} className="z-50 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-sm border border-rule bg-surface">
          <RadixSelect.Viewport className="max-h-64 p-1">
            {options.map((option) => (
              <RadixSelect.Item key={option.value} value={option.value} className="relative flex h-9 cursor-pointer select-none items-center rounded-sm py-2 pl-3 pr-9 text-sm text-ink outline-none data-highlighted:bg-panel data-[state=checked]:font-semibold data-[state=checked]:text-red-ink">
                <RadixSelect.ItemText>{option.label}</RadixSelect.ItemText>
                <RadixSelect.ItemIndicator className="absolute right-3 inline-flex items-center"><Check aria-hidden="true" size={15} /></RadixSelect.ItemIndicator>
              </RadixSelect.Item>
            ))}
          </RadixSelect.Viewport>
        </RadixSelect.Content>
      </RadixSelect.Portal>
    </RadixSelect.Root>
  )
}
