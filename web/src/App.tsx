import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { DEMO, analyze, getMarket, getScenario, getStart, saveScenario, type Analysis, type Market, type Position, type Start } from './api'
import { Banner } from './Banner'
import { Bars } from './Bars'
import { Companies } from './Companies'
import { AddCard, Card, PositionCard } from './Editor'
import { Expected, useAssumptions } from './Expected'
import { assignColors, day, percent, type Colors } from './format'
import type { Snapshot } from './flows'
import { Holdings } from './Holdings'
import { KeyFigures } from './KeyFigures'
import { keyOf, type Assumptions } from './numbers'
import { Overlap } from './Overlap'
import { Portfolio } from './Portfolio'
import { Risk } from './Risk'
import { remember } from './storage'
import { PHONE } from './touch'
import { Value, type NumbersProps, type Rival } from './Value'
import { scaleTo100, toWeight, totalOf } from './weights'
import { World } from './World'

/** What the portfolio is compared with; the name is shown, the positions are analysed. */
type Comparison = { id: string; name: string; positions: Position[] }
/** A step back also restores which portfolio changes are measured from. */
type Step = { positions: Position[]; base: Position[] }

const SECTIONS = [['world', 'World'], ['companies', 'Companies'], ['money', 'Assets and currencies'], ['bonds', 'Bonds'], ['value', 'Value and costs'], ['expected', 'Expected return'], ['risk', 'Risk'], ['funds', 'Funds'], ['holdings', 'All holdings']]
const NO_EQUITY = 'There are no equities in this portfolio.'
const NO_BONDS = 'There are no bonds in this portfolio.'

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

export function App() {
  const [start, setStart] = useState<Start | null>(null)
  const [positions, setPositions] = useState<Position[]>([])
  const [past, setPast] = useState<Step[]>([])
  /** The portfolio as opened, and its analysis: what changes are measured from */
  const [base, setBase] = useState<Position[]>([])
  const [before, setBefore] = useState<Snapshot | null>(null)
  const [scenarios, setScenarios] = useState<string[]>([])
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [result, setResult] = useState<Snapshot | null>(null)
  const [names, setNames] = useState<Record<string, string>>({})
  const [colors, setColors] = useState<Colors>({})
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [selected, setSelected] = useState<number | null>(null)
  const [panel, setPanel] = useState<'add' | 'save' | null>(null)
  const refresh = useRef(false)
  const [market, setMarket] = useState<Market | null>(null)
  const [marketError, setMarketError] = useState('')
  const refreshMarket = useRef(false)
  const [assumptions, setAssumptions] = useAssumptions()

  useEffect(() => {
    if (start) return
    getStart()
      .then((s) => {
        setStart(s)
        setPositions(s.positions)
        setBase(s.positions)
        setScenarios(s.scenarios)
      })
      .catch((e) => { setError(message(e)); setBusy(false) })
  }, [start, attempt])

  useEffect(() => {
    if (!start) return
    const controller = new AbortController()
    setBusy(true)
    // Wait for a pause, so a drag asks once
    const timer = setTimeout(() => {
      analyze({ positions, reference: comparison?.positions ?? null, refresh: refresh.current }, controller.signal)
        .then((analysis) => {
          setResult({ analysis, positions })
          setColors((old) => assignColors(old, analysis.labels))
          setNames((old) => ({ ...old, ...Object.fromEntries(positions.map((p, i) => [p.url ?? '', analysis.labels[i]])) }))
          setError('')
        })
        .catch((e) => { if (!controller.signal.aborted) setError(message(e)) })
        .finally(() => {
          if (controller.signal.aborted) return
          refresh.current = false
          setBusy(false)
        })
    }, 300)
    return () => { clearTimeout(timer); controller.abort() }
  }, [start, positions, comparison, attempt])

  const labels = useMemo(
    () => positions.map((p) => (p.url ? names[p.url] ?? 'Loading…' : p.name ?? 'Unknown')),
    [positions, names],
  )

  useEffect(() => {
    if (!result) return
    if (result.positions === base) return setBefore(result)
    if (before?.positions === base) return
    // Opened, then changed or refreshed before it was analysed
    const controller = new AbortController()
    analyze({ positions: base, reference: null }, controller.signal)
      .then((analysis) => setBefore({ analysis, positions: base }))
      .catch(() => {}) // only the "was" figures are missing; the main request reports errors
    return () => controller.abort()
  }, [result, base, before])

  const rival: Rival | null = useMemo(() => {
    if (comparison) return comparison
    const world = start && Object.entries(start.benchmarks)[0]
    return world ? { name: world[0], positions: world[1] } : null
  }, [start, comparison])

  // Prices and valuations don't depend on weights, so they're only asked for when a position is new
  const wanted = useMemo(
    () => new Map([...positions, ...base, ...(rival?.positions ?? [])].map((p) => [keyOf(p), { ...p, weight: 1 }])),
    [positions, base, rival],
  )
  const wantedKeys = [...wanted.keys()].sort().join('\n')
  const known = market !== null && [...wanted.keys()].every((key) => key in market.assets)
  useEffect(() => {
    if (!start || (known && !refreshMarket.current)) return
    const controller = new AbortController()
    getMarket([...wanted.values()], refreshMarket.current, controller.signal)
      .then((m) => { setMarket(m); setMarketError(''); refreshMarket.current = false })
      .catch((e) => { if (!controller.signal.aborted) setMarketError(message(e)) })
    return () => controller.abort()
  }, [start, wantedKeys, attempt])

  const change = (next: Position[], step = true) => {
    if (step) setPast((old) => [...old.slice(-49), { positions, base }])
    setPositions(next)
  }
  const undo = () => {
    setSelected(null)
    setPositions(past[past.length - 1].positions)
    setBase(past[past.length - 1].base)
    setPast(past.slice(0, -1))
  }

  const compareWith = async (id: string) => {
    if (!start) return
    const name = id.slice(2)
    try {
      if (!id) setComparison(null)
      else if (id === 'start') setComparison({ id, name: 'Starting portfolio', positions: start.positions })
      else if (id.startsWith('b:')) setComparison({ id, name, positions: start.benchmarks[name] })
      else setComparison({ id, name, positions: await getScenario(name) })
    } catch (e) {
      setError(message(e))
    }
  }
  const open = async (id: string) => {
    try {
      const next = id === 'start' ? start!.positions : await getScenario(id.slice(2))
      setSelected(null)
      change(next)
      setBase(next)
    } catch (e) {
      setError(message(e))
    }
  }
  const add = (position: Position) => {
    // Make room, so the total stays where it was
    change([...positions.map((p) => ({ ...p, weight: toWeight(p.weight * 100 * (1 - position.weight)) })), position])
  }

  const retry = () => { setError(''); setBusy(true); setAttempt((n) => n + 1) }
  const total = totalOf(positions)
  const analysis = result?.analysis
  const issues = [...(analysis?.issues ?? []), ...(market?.issues ?? [])]
  const numbers: NumbersProps | null = market && known && rival
    ? { market, positions, labels, colors, before: positions !== base ? base : null, rival } : null

  return (
    <>
      <div className="film">
        {DEMO && <Banner />}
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
            {!DEMO && <button disabled={busy || !start} title="Download the latest holdings from the fund providers"
              onClick={() => { refresh.current = refreshMarket.current = true; setBefore(null); retry() }}>
              {busy && refresh.current ? 'Refreshing…' : PHONE ? 'Refresh' : 'Refresh data'}
            </button>}
            <ThemeButton />
          </div>
        </header>

        <main className="stage" aria-busy={busy}>
          {error && (
            <div className="alert" role="alert">
              <p>{error}</p>
              <button onClick={retry}>Try again</button>
            </div>
          )}
          {analysis && issues.length > 0 && (
            <div className="alert" role="status">
              <strong>Some figures are incomplete</strong>
              <ul>{issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>
            </div>
          )}
          {!analysis && !error && <p className="waiting" role="status">{DEMO
            ? 'Starting the demo. The first visit downloads about 15 MB and can take half a minute.'
            : 'Reading your funds’ holdings. The first time can take a minute.'}</p>}

          {start && result && analysis && (
            <>
              <Portfolio analysis={analysis} analysed={result.positions} positions={positions} labels={labels} colors={colors}
                before={before?.positions === base && positions !== base ? before : null}
                comparedWith={comparison?.name ?? null} selected={selected} onSelect={setSelected} onChange={change}
                card={(effect) => selected !== null && (
                  <PositionCard key={selected} positions={positions} labels={labels} index={selected} colors={colors} effect={effect} onChange={change} onClose={() => setSelected(null)} />
                )} />
              {numbers && positions.length > 0 && <KeyFigures {...numbers} assumptions={assumptions} />}
              <div className="actions">
                <div className="opens">
                  <button data-opens-card className="primary" aria-expanded={panel === 'add'} onClick={() => setPanel(panel === 'add' ? null : 'add')}>Add a holding</button>
                  {panel === 'add' && <AddCard funds={start.funds?.filter((f) => !positions.some((p) => p.url === f.url))} onAdd={add} onClose={() => setPanel(null)} />}
                </div>
                <button disabled={past.length === 0} onClick={undo}>Undo</button>
                <label>
                  <span className="sr">Open a portfolio</span>
                  <select id="open" value="" onChange={(e) => open(e.target.value)}>
                    <option value="" disabled>Open…</option>
                    <option value="start">Starting portfolio ({start.file})</option>
                    {scenarios.map((n) => <option key={n} value={`s:${n}`}>{n}</option>)}
                  </select>
                </label>
                <div className="opens">
                  <button data-opens-card aria-expanded={panel === 'save'} onClick={() => setPanel(panel === 'save' ? null : 'save')}>Save as a scenario</button>
                  {panel === 'save' && <SaveCard positions={positions} onSaved={setScenarios} onClose={() => setPanel(null)} />}
                </div>
                {positions.length > 0 && total !== 100 && (
                  <p className="off" role="status">
                    {total < 100 ? `${+(100 - total).toFixed(2)}% isn’t assigned` : `${+(total - 100).toFixed(2)}% too much`}
                    {total > 0 && <button onClick={() => change(scaleTo100(positions))}>Scale to 100%</button>}
                  </p>
                )}
              </div>
            </>
          )}
        </main>
      </div>
      {analysis && <Details analysis={analysis} busy={busy} positions={positions} colors={colors} comparedWith={comparison?.name ?? null}
        numbers={numbers} waiting={marketError || 'Reading price histories. The first time can take half a minute.'} assumptions={assumptions} onAssume={setAssumptions} />}
    </>
  )
}

function Details({ analysis, busy, positions, colors, comparedWith, numbers, waiting, assumptions, onAssume }: {
  analysis: Analysis
  busy: boolean
  positions: Position[]
  colors: Colors
  comparedWith: string | null
  numbers: NumbersProps | null
  /** Shown until the numbers are there */
  waiting: string
  assumptions: Assumptions
  onAssume: (next: Assumptions) => void
}) {
  const missing = <p className="empty" role="status">{waiting}</p>
  const b = analysis.breakdowns
  const shared = { colors, comparedWith }
  const key = comparedWith && (
    <p className="compare-key">
      <span><i className="bar-key" />Your portfolio</span>
      <span><i className="tick-key" />{comparedWith}</span>
      <span>Last column: difference in points</span>
    </p>
  )

  return (
    <div className="details" data-busy={busy}>
      <nav className="sections" aria-label="Sections">
        {SECTIONS.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}
        {DEMO && <span className="invented">Invented<span className="wide"> data</span></span>}
      </nav>

      <section id="world" className="band film">
        <h2>Where in the world</h2>
        {key}
        <div className="map-and-list">
          <World entries={b.country} comparedWith={comparedWith} />
          <Bars title="Countries" entries={b.country} top={9} empty="No country data." {...shared} />
        </div>
      </section>

      <section id="companies" className="band">
        <h2>The companies you own</h2>
        <p className="lead">
          Equities are <b>{percent(analysis.equity)}</b> of the portfolio, and this section shows shares of that part.
          {comparedWith && analysis.active_share !== null && <> Your stocks differ from {comparedWith} by <b>{percent(analysis.active_share, 0)}</b> (0% is identical, 100% has nothing in common).</>}
        </p>
        {b.stock.length > 0 ? <Companies entries={b.stock} {...shared} /> : <p className="empty">{NO_EQUITY}</p>}
        {b.stock.length > 0 && (
          <>
            {key}
            <div className="columns two">
              <Bars title="Largest holdings" entries={b.stock} companies empty={NO_EQUITY} {...shared} />
              <Bars title="Sectors" entries={b.equity_sector} top={12} empty={NO_EQUITY} {...shared} />
            </div>
            <details>
              <summary>Countries, counting only your equities</summary>
              <Bars title="" entries={b.equity_country} empty={NO_EQUITY} {...shared} />
            </details>
          </>
        )}
      </section>

      <section id="money" className="band tint">
        <h2>Assets and currencies</h2>
        {key}
        <div className="columns two">
          <Bars title="Asset classes" entries={b.asset_class} empty="Nothing to show yet." {...shared} />
          <Bars title="Currencies" note="After hedging, where you’ve set it." entries={b.currency} empty="No currency data." {...shared} />
        </div>
      </section>

      <section id="bonds" className="band">
        <h2>Inside your bonds</h2>
        <p className="lead">Bonds are <b>{percent(analysis.bond)}</b> of the portfolio, and this section shows shares of that part.</p>
        {b.bond_type.length > 0 && (
          <>
            {key}
            <div className="columns two">
              <Bars title="Types" note="“Unknown”: the provider doesn’t say." entries={b.bond_type} empty={NO_BONDS} {...shared} />
              <Bars title="Maturities" note="“N/A”: the provider doesn’t say." entries={b.bond_maturity} empty={NO_BONDS} {...shared} />
            </div>
            <details>
              <summary>Countries, counting only your bonds</summary>
              <Bars title="" entries={b.bond_country} empty={NO_BONDS} {...shared} />
            </details>
          </>
        )}
      </section>

      <section id="value" className="band tint">
        <h2>What you’re paying</h2>
        {numbers ? <Value {...numbers} /> : missing}
      </section>

      <section id="expected" className="band">
        <h2>What you might earn</h2>
        {numbers ? <Expected {...numbers} assumptions={assumptions} onAssume={onAssume} /> : missing}
      </section>

      <section id="risk" className="band tint">
        <h2>How bumpy it has been</h2>
        {numbers ? <Risk {...numbers} assumptions={assumptions} /> : missing}
      </section>

      <section id="funds" className="band">
        <h2>Do your funds repeat each other?</h2>
        <p className="lead">How much of each pair of equity funds is the same stocks at the same weight. 100% means identical.</p>
        <div className="map-and-list">
          <Overlap overlap={analysis.overlap} />
          {!DEMO && <div>
            <h3>Data from</h3>
            <ul className="freshness">
              {analysis.sources.map((s) => <li key={s.fund}><span>{s.fund}</span><span>{s.downloaded ? day(s.downloaded) : 'Not available'}</span></li>)}
            </ul>
          </div>}
        </div>
      </section>

      <section id="holdings" className="band tint">
        <h2>All holdings</h2>
        <Holdings positions={positions} />
      </section>
    </div>
  )
}

function SaveCard({ positions, onSaved, onClose }: { positions: Position[]; onSaved: (names: string[]) => void; onClose: () => void }) {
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
    <Card label="Save as a scenario" className="drop" onClose={onClose}>
      <h3>Save as a scenario</h3>
      <form onSubmit={save}>
        <label className="field">
          <span>Name</span>
          <input id="scenario-name" autoFocus value={name} onChange={(e) => { setName(e.target.value); setStatus(null) }} placeholder="Less US" required />
        </label>
        <button className="primary">Save</button>
        {status && <p className={status.failed ? 'alert' : 'note'} role="status">{status.text}</p>}
      </form>
    </Card>
  )
}

function ThemeButton() {
  const toggle = () => {
    const root = document.documentElement
    const current = root.dataset.theme ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
    root.dataset.theme = current === 'dark' ? 'light' : 'dark'
    remember('theme', root.dataset.theme)
  }
  return <button title="Light or dark for the lower half of the page" onClick={toggle}>{PHONE ? 'Theme' : 'Switch theme'}</button>
}
