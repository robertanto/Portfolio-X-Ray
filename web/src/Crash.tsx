import { Component, type ReactNode } from 'react'

/** Without this, React answers any error while drawing by emptying the whole page. */
export class Crash extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error(String(error)) }
  }
  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <main className="film stage">
        <div className="alert" role="alert">
          <p><b>Something went wrong and the page stopped.</b> Reloading starts it again. Saved scenarios are kept, other changes are lost.</p>
          <p>If it keeps happening, turn off page translation and browser extensions for this page. ({error.message})</p>
          <button onClick={() => location.reload()}>Reload</button>
        </div>
      </main>
    )
  }
}
