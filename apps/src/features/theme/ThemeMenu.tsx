import { Check, Laptop, Moon, Sun } from 'lucide-react'
import { DropdownMenu, Tooltip } from 'radix-ui'
import { useState } from 'react'
import { saveTheme } from '../settings/SettingsApi'
import type { Theme } from './ThemeStore'
import { useThemeStore } from './ThemeStore'

const options: Array<{ value: Theme; label: string; icon: typeof Sun }> = [
  { value: 'light', label: 'Light', icon: Sun }, { value: 'dark', label: 'Dark', icon: Moon }, { value: 'system', label: 'System', icon: Laptop },
]

export function ThemeMenu() {
  const theme = useThemeStore((state) => state.theme)
  const [error, setError] = useState(false)
  const choose = (value: Theme) => {
    setError(false)
    saveTheme(value).catch(() => {
      setError(true)
      setTimeout(() => setError(false), 4000)
    })
  }
  const current = options.find((option) => option.value === theme) ?? options[2]
  const CurrentIcon = current.icon
  return <span className="relative">{error ? <span role="alert" className="absolute right-0 top-11 z-50 whitespace-nowrap rounded-sm border border-rule bg-critical-surface px-2 py-1 text-xs font-semibold text-critical">Couldn't save your theme</span> : null}<Tooltip.Provider delayDuration={300}><Tooltip.Root><DropdownMenu.Root modal={false}>
    <DropdownMenu.Trigger asChild><button className="icon-button" type="button" aria-label="Change color theme"><CurrentIcon size={20} strokeWidth={1.5} /></button></DropdownMenu.Trigger>
    <DropdownMenu.Portal><DropdownMenu.Content className="menu-content" align="end" sideOffset={8}>
      <DropdownMenu.Label className="menu-label">Appearance</DropdownMenu.Label>
      {options.map((option) => {
        const Icon = option.icon
        return (
          <DropdownMenu.Item className="menu-item" key={option.value} onSelect={() => choose(option.value)}>
            <Icon size={16} strokeWidth={1.5} />
            <span>{option.label}</span>
            {theme === option.value && <Check className="ml-auto text-red-ink" size={16} strokeWidth={1.5} />}
          </DropdownMenu.Item>
        )
      })}
    </DropdownMenu.Content></DropdownMenu.Portal>
  </DropdownMenu.Root><Tooltip.Portal><Tooltip.Content className="tooltip-content" sideOffset={6}>Change theme<Tooltip.Arrow className="fill-ink" /></Tooltip.Content></Tooltip.Portal></Tooltip.Root></Tooltip.Provider></span>
}
