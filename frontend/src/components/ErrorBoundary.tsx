import { Component, type ReactNode } from 'react'
import { AlertTriangle, RotateCw } from 'lucide-react'

type State = { error: Error | null }

/** Keeps one broken page (or a failed lazy chunk after a deploy) from blanking the whole console. */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div role="alert" className="mx-auto mt-16 max-w-md rounded-xl border border-line bg-white p-6 text-center shadow-sm">
        <AlertTriangle className="mx-auto size-6 text-[#b07800]" />
        <h2 className="mt-3 font-semibold">This page failed to load</h2>
        <p className="mt-1 text-sm text-ink-2">{this.state.error.message || 'Unexpected error'}</p>
        <button onClick={() => window.location.reload()} className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-brand-700 px-3 py-2 text-sm font-medium text-white hover:bg-brand-900">
          <RotateCw className="size-3.5" />Reload
        </button>
      </div>
    )
  }
}
