import { Slot } from 'radix-ui'
import type { ButtonHTMLAttributes } from 'react'
import { cn } from '../lib/Utils'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost'
  size?: 'md' | 'sm'
  /** Style the single child (a router Link) as the button instead of rendering a <button>. */
  asChild?: boolean
}

/** Primary is ink, never red; one per view. Secondary is outlined, ghost is text only. */
export function Button({ className, variant = 'primary', size = 'md', asChild = false, ...props }: ButtonProps) {
  const Component = asChild ? Slot.Root : 'button'
  return <Component className={cn(
    'inline-flex cursor-pointer items-center justify-center gap-2 rounded-sm border border-transparent text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring disabled:cursor-not-allowed disabled:opacity-45',
    size === 'md' ? 'h-10 px-4' : 'h-8 px-3',
    variant === 'primary' && 'bg-ink text-on-ink hover:bg-ink-hover',
    variant === 'secondary' && 'border-line bg-surface text-ink hover:bg-panel',
    variant === 'ghost' && 'text-ink-muted hover:bg-panel hover:text-ink', className,
  )} {...props} />
}
