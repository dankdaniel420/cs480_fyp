import { Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from './Button'

/** The one full-screen loader: the lockup over a status line while the session is restored at start-up. */
export function AppLoading() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 10_000)
    return () => clearTimeout(timer)
  }, [])
  return (
    <main className="grid min-h-screen place-items-center bg-canvas p-6" aria-busy="true">
      <div className="grid justify-items-center gap-6">
        <div className="flex items-center gap-3">
          <span aria-hidden="true" className="h-8 w-[3px] shrink-0 bg-red" />
          <div>
            <p className="text-lg font-semibold text-ink">Sentinel</p>
            <p className="text-xs text-ink-muted">Operations center</p>
          </div>
        </div>
        <p className="flex items-center gap-2 text-xs text-ink-muted" role="status">
          <Loader2 aria-hidden="true" className="motion-safe:animate-spin" size={14} strokeWidth={1.5} />
          {slow ? 'Still connecting to Sentinel. Check your network or try again.' : 'Restoring your session…'}
        </p>
        {slow ? <Button variant="secondary" size="sm" onClick={() => window.location.reload()}>Try again</Button> : null}
      </div>
    </main>
  )
}
