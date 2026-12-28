import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { analyze, getScenario, getStart, saveScenario, type Analysis, type Position, type Start } from './api'
import { Bars } from './Bars'
import { Editor } from './Editor'
import { Flow } from './Flow'
import { assignColors, day, percent, type Colors } from './format'
import { Holdings } from './Holdings'
import { Overlap } from './Overlap'

const TABS = ['Overview', 'Equities', 'Bonds', 'Funds', 'Holdings'] as const
type Tab = (typeof TABS)[number]

/** What the portfolio is compared with; the name is shown, the positions are analysed. */
type Comparison = { id: string; name: string; positions: Position[] }

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

export function App() {
  const [start, setStart] = useState<Start | null>(null)
  const [positions, setPositions] = useState<Position[]>([])
  const [scenarios, setScenarios] = useState<string[]>([])
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [names, setNames] = useState<Record<string, string>>({})
  const [colors, setColors] = useState<Colors>({})
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<Tab>('Overview')
  const [attempt, setAttempt] = useState(0)
  const refresh = useRef(false)

  useEffect(() => {
    if (start) return
    getStart()
      .then((s) => {
        setStart(s)
        setPositions(s.positions)
        setScenarios(s.scenarios)
      })
      .catch((e) => { setError(message(e)); setBusy(false) })
  }, [start, attempt])

  useEffect(() => {
    if (!start) return
    const controller = new AbortController()
    setBusy(true)
    // Wait for a pause, so dragging a slider asks once
    const timer = setTimeout(() => {
      analyze({ positions, reference: comparison?.positions ?? null, refresh: refresh.current }, controller.signal)
        .then((result) => {
          refresh.current = false
          setAnalysis(result)
          setColors((old) => assignColors(old, result.labels))
          setNames((old) => ({ ...old, ...Object.fromEntries(positions.map((p, i) => [p.url ?? '', result.labels[i]])) }))
          setError('')
          setBusy(false)
        })
        .catch((e) => {
          if (controller.signal.aborted) return
          refresh.current = false
          setError(message(e))
          setBusy(false)
        })
    }, 300)
    return () => { clearTimeout(timer); controller.abort() }
  }, [start, positions, comparison, attempt])

  const labels = useMemo(
    () => positions.map((p) => (p.url ? names[p.url] ?? 'Loading…' : p.name ?? 'Unknown')),
    [positions, names],
  )

  const compareWith = async (id: string) => {
    if (!start) return
    const [kind, name] = [id.slice(0, 2), id.slice(2)]
    try {
      if (!id) setComparison(null)
      else if (id === 'start') setComparison({ id, name: 'Starting portfolio', positions: start.positions })
      else if (kind === 'b:') setComparison({ id, name, positions: start.benchmarks[name] })
      else setComparison({ id, name, positions: await getScenario(name) })
    } catch (e) {
      setError(message(e))
    }
  }

  const open = async (id: string) => {
    try {
      setPositions(id === 'start' ? start!.positions : await getScenario(id.slice(2)))
    } catch (e) {
      setError(message(e))
    }
  }

  const retry = () => { setError(''); setBusy(true); setAttempt((n) => n + 1) }

  return (
    <div className="app">
      <header>
        <h1>Portfolio X-Ray</h1>
        <div className="tools">
          <label className="inline">
            <span>Compare with</span>
            <select id="compare" value={comparison?.id ?? ''} onChange={(e) => compareWith(e.target.value)} disabled={!start}>
              <option value="">Nothing</option>
              <option value="start">Starting portfolio</option>
              <optgroup label="Benchmarks">
                {Object.keys(start?.benchmarks ?? {}).map((n) => <option key={n} value={`b:${n}`}>{n}</option>)}
              </optgroup>
              {scenarios.length > 0 && (
                <optgroup label="Saved scenarios">
                  {scenarios.map((n) => <option key={n} value={`s:${n}`}>{n}</option>)}
                </optgroup>
              )}
            </select>
          </label>
          <button disabled={busy || !start} title="Download the latest holdings from the fund providers"
            onClick={() => { refresh.current = true; retry() }}>
            {busy && refresh.current ? 'Refreshing…' : 'Refresh data'}
          </button>
          <ThemeButton />
        </div>
      </header>

      <div className="layout">
        <aside aria-label="Your portfolio">
          <h2>Positions</h2>
          {start && (
            <>
              <label className="field">
                <span>Open</span>
                <select id="open" value="" onChange={(e) => open(e.target.value)}>
                  <option value="" disabled>Choose a portfolio…</option>
                  <option value="start">Starting portfolio ({start.file})</option>
                  {scenarios.map((n) => <option key={n} value={`s:${n}`}>{n}</option>)}
                </select>
              </label>
              <Editor positions={positions} labels={labels} colors={colors} onChange={setPositions} />
              <SaveScenario positions={positions} onSaved={setScenarios} />
            </>
          )}
        </aside>

        <main aria-busy={busy}>
          {error && (
            <div className="alert" role="alert">
              <p>{error}</p>
              <button onClick={retry}>Try again</button>
            </div>
          )}
          {analysis && analysis.issues.length > 0 && (
            <div className="alert" role="status">
              <strong>Some figures are incomplete</strong>
              <ul>{analysis.issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>
            </div>
          )}
          {!analysis && !error && <p className="empty">Reading your funds’ holdings. The first time can take a minute.</p>}
          {analysis && (
            <div className="results" data-busy={busy}>
              <Flow analysis={analysis} colors={colors} />
              <nav className="tabs" aria-label="Details">
                {TABS.map((t) => <button key={t} aria-current={tab === t ? 'page' : undefined} onClick={() => setTab(t)}>{t}</button>)}
              </nav>
              <Details tab={tab} analysis={analysis} colors={colors} positions={positions} comparedWith={comparison?.name ?? null} />
            </div>
          )}
        </main>
      </div>
    </div>
  )
}

function Details({ tab, analysis, colors, positions, comparedWith }: {
  tab: Tab
  analysis: Analysis
  colors: Colors
  positions: Position[]
  comparedWith: string | null
}) {
  const b = analysis.breakdowns
  const shared = { colors, comparedWith }
  const key = comparedWith && (
    <p className="compare-key">
      <span><i className="bar-key" />Your portfolio</span>
      <span><i className="tick-key" />{comparedWith}</span>
      <span>Last column: difference in percentage points</span>
    </p>
  )

  if (tab === 'Holdings') return <Holdings positions={positions} />
  if (tab === 'Overview') {
    return (
      <>
        {key}
        <div className="columns">
          <Bars title="Asset classes" entries={b.asset_class} empty="Nothing to show yet." {...shared} />
          <Bars title="Currencies" note="After hedging, where you’ve set it." entries={b.currency} empty="No currency data." {...shared} />
          <Bars title="Countries" entries={b.country} empty="No country data." {...shared} />
        </div>
      </>
    )
  }
  if (tab === 'Equities') {
    return (
      <>
        <p className="lead">
          Equities are <b>{percent(analysis.equity)}</b> of the portfolio. Everything here is a share of that part.
          {comparedWith && analysis.active_share !== null && <> Your stocks differ from {comparedWith} by <b>{percent(analysis.active_share, 0)}</b> (active share: 0% is identical, 100% shares nothing).</>}
        </p>
        {key}
        <div className="columns">
          <Bars title="Largest stocks" note="Added up across all your funds." entries={b.stock} top={15} empty="There are no equities in this portfolio." {...shared} />
          <Bars title="Sectors" entries={b.equity_sector} top={15} empty="There are no equities in this portfolio." {...shared} />
          <Bars title="Countries" entries={b.equity_country} top={15} empty="There are no equities in this portfolio." {...shared} />
        </div>
      </>
    )
  }
  if (tab === 'Bonds') {
    return (
      <>
        <p className="lead">Bonds are <b>{percent(analysis.bond)}</b> of the portfolio. Everything here is a share of that part.</p>
        {key}
        <div className="columns">
          <Bars title="Types" note="“Unknown” means the provider doesn’t say." entries={b.bond_type} empty="There are no bonds in this portfolio." {...shared} />
          <Bars title="Maturities" note="“N/A” means the provider doesn’t say." entries={b.bond_maturity} empty="There are no bonds in this portfolio." {...shared} />
          <Bars title="Countries" entries={b.bond_country} empty="There are no bonds in this portfolio." {...shared} />
        </div>
      </>
    )
  }
  return (
    <div className="stacked">
      <section>
        <h3>Overlap between equity funds</h3>
        <p className="note">How much of each pair is the same stocks at the same weight. 100% means identical.</p>
        <Overlap overlap={analysis.overlap} />
      </section>
      <section>
        <h3>Data freshness</h3>
        <ul className="freshness">
          {analysis.sources.map((s) => (
            <li key={s.fund}><span>{s.fund}</span><span>{s.downloaded ? day(s.downloaded) : 'Not available'}</span></li>
          ))}
        </ul>
      </section>
    </div>
  )
}

function SaveScenario({ positions, onSaved }: { positions: Position[]; onSaved: (names: string[]) => void }) {
  const [name, setName] = useState('')
  const [status, setStatus] = useState<{ text: string; failed: boolean } | null>(null)

  const save = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const saved = await saveScenario(name, positions)
      onSaved(saved.scenarios)
      setStatus({ text: `Saved as “${saved.name}”.`, failed: false })
      setName('')
    } catch (e) {
      setStatus({ text: message(e), failed: true })
    }
  }

  return (
    <form className="save" onSubmit={save}>
      <label className="field">
        <span>Save as a scenario</span>
        <input id="scenario-name" value={name} onChange={(e) => { setName(e.target.value); setStatus(null) }} placeholder="Less US" required />
      </label>
      <button>Save</button>
      {status && <p className={status.failed ? 'alert' : 'note'} role="status">{status.text}</p>}
    </form>
  )
}

function ThemeButton() {
  const toggle = () => {
    const root = document.documentElement
    const current = root.dataset.theme ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
    root.dataset.theme = current === 'dark' ? 'light' : 'dark'
    localStorage.setItem('theme', root.dataset.theme)
  }
  return <button onClick={toggle}>Switch theme</button>
}
