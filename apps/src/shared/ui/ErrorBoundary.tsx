import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Button } from './Button'

type Props = { children: ReactNode }
type State = { error: Error | null }

/**
 * Last line of defence: a render error anywhere below shows a message instead
 * of a blank page. Class component because React has no hook equivalent.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Unhandled UI error', error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children

    return (
      <main className="grid min-h-screen place-items-center bg-canvas p-6 text-ink">
        <section className="w-full max-w-md border border-rule bg-surface p-6 text-center">
          <h1 className="text-xl font-semibold">Something went wrong</h1>
          <p className="mt-2 text-ink-muted">
            The page failed to render. Reloading usually clears it; if it keeps happening, the
            details are in the browser console.
          </p>
          <Button className="mt-6" onClick={() => window.location.reload()}>
            Reload the page
          </Button>
        </section>
      </main>
    )
  }
}
