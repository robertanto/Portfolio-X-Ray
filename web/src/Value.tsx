import { DEMO, WORLD_NAME, type Market, type Position } from './api'
import { positionColor, shortPercent, type Colors } from './format'
import { fundamentals, keyOf, ratio, type Figure, type Fundamentals } from './numbers'

/** A portfolio to put next to yours: its name heads a column */
export type Rival = { name: string; positions: Position[] }
/** What the sections built on market data share */
export type NumbersProps = {
  market: Market
  positions: Position[]
  labels: string[]
  colors: Colors
  /** The portfolio before your changes, if you made any */
  before: Position[] | null
  rival: Rival
}

const times = (value: number) => value.toFixed(1)
const years = (value: number) => `${value.toFixed(1)} years`
const cost = (value: number) => `${(value * 100).toFixed(2)}%`
/** With a sign when some funds don't say what they cost */
export const totalCost = ({ ter, atLeast }: Fundamentals) => (ter === null ? null : `${atLeast ? '≥ ' : ''}${cost(ter)}`)

const ROWS: [Figure, string, string, (v: number) => string][] = [
  ['pe', 'Price / earnings', 'Years of today’s profits you pay for your shares', times],
  ['pb', 'Price / book', 'Price against what the companies own, minus debts', times],
  ['yield', 'Bond yield', 'Per year, if your bonds are held to the end', shortPercent],
  ['duration', 'Bond duration', 'A 1-point rise in rates costs about 1% for each year', years],
  ['coupon', 'Average coupon', 'Interest your bonds pay per year', shortPercent],
  ['ter', 'Fund costs', 'Per year, on the whole portfolio', cost],
]

/** Figures side by side: yours, before your changes, and the rival's */
export function Figures({ rows, before, rival }: {
  rows: { name: string; help?: string; values: (string | null)[] }[]
  before: boolean
  rival: string
}) {
  return (
    <table className="figures">
      <thead>
        <tr><td /><th scope="col">Yours</th>{before && <th scope="col">Before</th>}<th scope="col">{rival}</th></tr>
      </thead>
      <tbody>
        {rows.map(({ name, help, values }) => (
          <tr key={name}>
            <th scope="row">{name}{help && <small>{help}</small>}</th>
            {values.map((v, i) => <td key={i}>{v ?? '–'}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function Value({ market, positions, labels, colors, before, rival }: NumbersProps) {
  const yours = fundamentals(positions, market)
  const columns = [yours, ...(before ? [fundamentals(before, market)] : []), fundamentals(rival.positions, market)]
  const theirs = columns[columns.length - 1]
  const funds = positions
    .map((p, i) => ({ label: labels[i], asset: market.assets[keyOf(p)], fund: Boolean(p.url) }))
    .filter((f) => f.fund && f.asset)
  const borrowed = funds.filter((f) => f.asset.kind === 'equity' && f.asset.pe === null)
  const silent = funds.filter((f) => f.asset.ter === null)
  const noYield = funds.filter((f) => f.asset.kind === 'bond' && f.asset.yield === null)

  return (
    <>
      {yours.pe !== null && (
        <p className="lead">
          You pay <b>{times(yours.pe)}</b> years of today’s profits for your shares
          {theirs.pe !== null && <>, against <b>{times(theirs.pe)}</b> for {rival.name}</>}.
          {yours.ter !== null && <> Your funds cost {yours.atLeast && 'at least '}<b>{cost(yours.ter)}</b> a year.</>}
        </p>
      )}
      <div className="side-by-side">
        <Figures before={Boolean(before)} rival={rival.name}
          rows={ROWS.map(([key, name, help, show]) => ({ name, help, values: columns.map((c) => (key === 'ter' ? totalCost(c) : c[key] === null ? null : show(c[key]))) }))} />
        <div>
          <h3>Fund by fund</h3>
          <div className="scroll">
            <table className="figures by-fund">
              <thead><tr><td /><th scope="col">P/E</th><th scope="col">P/B</th><th scope="col">Yield</th><th scope="col">Duration</th><th scope="col">Costs</th></tr></thead>
              <tbody>
                {funds.map(({ label, asset }) => {
                  const shown = (name: 'pe' | 'pb') => {
                    const value = asset.kind === 'equity' ? ratio(asset, market, name) : null
                    return value === null ? '–' : `${asset[name] === null ? '≈ ' : ''}${times(value)}`
                  }
                  return (
                    <tr key={label}>
                      <th scope="row"><span className="named"><i style={{ background: positionColor(colors, label) }} />{label}</span></th>
                      <td>{shown('pe')}</td><td>{shown('pb')}</td>
                      <td>{asset.yield === null ? '–' : shortPercent(asset.yield)}</td>
                      <td>{asset.duration === null ? '–' : times(asset.duration)}</td>
                      <td>{asset.ter === null ? '–' : cost(asset.ter)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <div className="notes">
            {borrowed.length > 0 && <p>≈ Not published, so borrowed from the index the fund follows, or from {WORLD_NAME}.</p>}
            {noYield.length > 0 && <p>Bond figures leave out {list(noYield.map((f) => f.label))}: not published.</p>}
            {silent.length > 0 && <p>Costs leave out {list(silent.map((f) => f.label))}: not published.</p>}
            {!DEMO && <p>P/E uses the last twelve months and skips companies that lost money, so it flatters a bit.</p>}
          </div>
        </div>
      </div>
    </>
  )
}

export const list = (names: string[]) => new Intl.ListFormat('en-GB').format(names)
