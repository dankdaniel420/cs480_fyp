import { AlertTriangle, Inbox, Loader2 } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { stillLoading } from '../lib/Loading'
import { Button } from './Button'
import { Skeleton, type SkeletonLayout } from './Skeleton'

type LoadingStateProps = {
  /** Names the thing: "Loading incidents…". */
  label: string
  /** The page's real layout, shown as placeholders after 300 ms. */
  skeleton?: SkeletonLayout
  /** Who is slow, said after 10 s: "The judge service is slow to respond." */
  slowHint?: string
}

/** First load of a page or section: a status line now, placeholders after 300 ms, the slow service after 10 s. */
export function LoadingState({ label, skeleton = 'lines', slowHint }: LoadingStateProps) {
  const [phase, setPhase] = useState<'line' | 'skeleton' | 'slow'>('line')
  useEffect(() => {
    const showSkeleton = setTimeout(() => setPhase('skeleton'), 300)
    const showSlow = setTimeout(() => setPhase('slow'), 10_000)
    return () => {
      clearTimeout(showSkeleton)
      clearTimeout(showSlow)
    }
  }, [])
  const text = phase === 'slow' ? stillLoading(label, slowHint) : label
  return (
    <section aria-busy="true" aria-label={label} className="space-y-6">
      <p className="flex items-center gap-2 text-xs text-ink-muted" role="status">
        <Loader2 aria-hidden="true" className="motion-safe:animate-spin" size={14} strokeWidth={1.5} />
        {text}
      </p>
      {phase === 'line' ? null : <Skeleton layout={skeleton} />}
    </section>
  )
}

/** Placeholder shown when a request succeeded but there is nothing to show. */
export function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <section className="border border-rule bg-surface px-6 py-12 text-center">
      <Inbox aria-hidden="true" className="mx-auto text-ink-subtle" size={20} strokeWidth={1.5} />
      <p className="mt-3 font-semibold text-ink">{title}</p>
      <p className="mt-1 text-ink-muted">{description}</p>
    </section>
  )
}

type ErrorStateProps = {
  message: string
  /** What the user can do about it — usually which service is unreachable. */
  hint?: ReactNode
  onRetry?: () => void
}

/** Failure banner. Pages keep any already-loaded data visible beneath it. */
export function ErrorState({ message, hint, onRetry }: ErrorStateProps) {
  return (
    <section className="bg-critical-surface p-6" role="alert">
      <p className="flex items-center gap-2 font-semibold text-critical">
        <AlertTriangle aria-hidden="true" size={16} strokeWidth={1.5} />
        {message}
      </p>
      {hint ? <p className="mt-1 text-ink-muted">{hint}</p> : null}
      {onRetry ? (
        <Button className="mt-4" size="sm" variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </section>
  )
}
