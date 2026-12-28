import { useEffect, useRef, useState } from 'react'
import { percent, positionColor, shortPercent } from './format'
import { byYear, commonWindow, correlations, expected, keyOf, risk, type Assumptions, type Risk as Past, type Window } from './numbers'
import { Figures, list, type NumbersProps } from './Value'

const monthName = (month: string) => new Date(`${month}-15`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })
/** A month before or after another one */
const shift = (month: string, by: number) => {
  const d = new Date(`${month}-15`)
  d.setMonth(d.getMonth() + by)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}
const signed = (value: number) => shortPercent(value).replace('-', '−')

export function Risk({ market, positions, labels, colors, before, rival, assumptions }: NumbersProps & { assumptions: Assumptions }) {
  const window = commonWindow([positions, rival.positions, ...(before ? [before] : [])], market)
  const yours = window && risk(positions, market, window)
  const theirs = window && risk(rival.positions, market, window)
  if (!window || !yours) return <p className="empty">There isn’t enough price history here: at least three years are needed.</p>
  const was = before && risk(before, market, window)

  const name = new Map(positions.map((p, i) => [keyOf(p), labels[i]]))
  const pasts = [yours, ...(before ? [was] : []), theirs]
  const portfolios = [positions, ...(before ? [before] : []), rival.positions]
  const show = (value: (p: Past, i: number) => string | null) => pasts.map((p, i) => p && value(p, i))
  const ahead = (p: Past, i: number) => {
    const next = expected(portfolios[i], market, assumptions)
    return next === null || market.cash_rate === null || !p.volatility ? null : ((next - market.cash_rate) / p.volatility).toFixed(2).replace('-', '−')
  }
  const rows = [
    { name: 'Return per year', help: 'In euro, after fund costs', values: show((p) => signed(p.yearly)) },
    { name: 'Volatility', help: 'In two years out of three, the return is within this distance of its average', values: show((p) => shortPercent(p.volatility)) },
    { name: 'Worst fall', help: 'From a peak, by month-end prices', values: show((p) => `${signed(p.worst)}`) },
    { name: 'Sharpe ratio, past', help: 'Return above cash, per unit of volatility', values: show((p) => p.sharpe === null ? null : p.sharpe.toFixed(2).replace('-', '−')) },
    { name: 'Sharpe ratio, expected', help: 'The same, with the expected return above', values: show(ahead) },
  ]

  const used = positions.map((p) => market.assets[keyOf(p)]).filter(Boolean)
  const standing = positions.filter((p, i) => positions.findIndex((q) => keyOf(q) === keyOf(p)) === i && market.assets[keyOf(p)]?.stand_in
    && market.months[window.start] < market.assets[keyOf(p)].since!)
  const paying = positions.filter((p) => market.assets[keyOf(p)]?.distributing)
  const parts = [...yours.parts].sort((a, b) => b.risk - a.risk)
  const widest = Math.max(...parts.map((p) => Math.max(p.risk, p.weight)))
  const related = parts.filter((p) => market.assets[p.key].kind !== 'cash').map((p) => p.key)

  return (
    <>
      <p className="lead">
        If you had held today’s mix since the end of {monthName(shift(market.months[window.start], -1))}, putting the weights back in place every month,
        you’d have earned <b>{signed(yours.yearly)}</b> a year. At its worst it was down <b>{shortPercent(-yours.worst)}</b>, in {monthName(market.months[yours.worstAt])}.
      </p>
      <div className="side-by-side wide-left">
        <Growth yours={yours} theirs={theirs} rival={rival.name} window={window} months={market.months} />
        <div>
          <Figures rows={rows} before={Boolean(before)} rival={rival.name} />
          <div className="notes">
            {yours.sharpe !== null && yours.margin !== null && (
              <p>
                {Math.round((yours.returns.length / 12) * 10) / 10} years is little data: your real Sharpe ratio could be anywhere
                from {(yours.sharpe - yours.margin).toFixed(1).replace('-', '−')} to {(yours.sharpe + yours.margin).toFixed(1).replace('-', '−')}.
              </p>
            )}
          </div>
        </div>
      </div>
      <div className="notes">
        {standing.map((p) => (
          <p key={keyOf(p)}>{name.get(keyOf(p))} only has prices since {monthName(market.assets[keyOf(p)].since!)}. Before that, {market.assets[keyOf(p)].stand_in} stands in for it.</p>
        ))}
        {paying.length > 0 && <p>{list(paying.map((p) => name.get(keyOf(p))!))}: dividends paid out aren’t counted, so past returns are understated.</p>}
        {yours.missing.length > 0 && <p>Left out, for lack of prices: {list(yours.missing.map((k) => name.get(k)!))}.</p>}
      </div>

      <details>
        <summary>Year by year</summary>
        <Years yours={yours} theirs={theirs} rival={rival.name} window={window} months={market.months} />
      </details>

      <div className="side-by-side later">
        <div>
          <h3>Where the ups and downs come from</h3>
          <p className="compare-key">
            <span><i className="bar-key" />Share of the risk</span>
            <span><i className="tick-key" />Share of the money</span>
          </p>
          <div className="bars risk-bars">
            <ul>
              {parts.map((p) => (
                <li key={p.key}>
                  <span className="bar-label"><span className="named"><i style={{ background: positionColor(colors, name.get(p.key)!) }} />{name.get(p.key)}</span></span>
                  <span className="bar-track">
                    <span className="bar" style={{ width: `${(Math.max(p.risk, 0) / widest) * 100}%` }} />
                    <span className="tick" style={{ left: `${(p.weight / widest) * 100}%` }} />
                  </span>
                  <span className="bar-value">{percent(p.risk, 0).replace('-', '−')}</span>
                  <span className="bar-change">{percent(p.weight, 0)}</span>
                </li>
              ))}
            </ul>
          </div>
          {parts.some((p) => p.risk < -0.005) && <p className="note">Below zero: it softened the rest.</p>}
        </div>
        {used.length > 1 && related.length > 1 && (
          <div>
            <h3>How they move together</h3>
            <p className="note">1 means always in step, 0 unrelated, −1 opposite. Holdings close to 1 don’t spread your risk.</p>
            <Correlations matrix={correlations(related, market, window)} names={related.map((k) => name.get(k)!)} colors={related.map((k) => positionColor(colors, name.get(k)!))} />
          </div>
        )}
      </div>
    </>
  )
}

function Years({ yours, theirs, rival, window, months }: { yours: Past; theirs: Past | null; rival: string; window: Window; months: string[] }) {
  const others = theirs && byYear(theirs.returns, months, window)
  return (
    <table className="figures years">
      <thead><tr><td /><th scope="col">Yours</th>{others && <th scope="col">{rival}</th>}</tr></thead>
      <tbody>
        {byYear(yours.returns, months, window).map((y, i) => (
          <tr key={y.year}>
            <th scope="row">{y.year}{y.months < 12 && <small>{y.months} {y.months === 1 ? 'month' : 'months'}</small>}</th>
            <td>{signed(y.value)}</td>{others && <td>{signed(others[i].value)}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function Growth({ yours, theirs, rival, window, months }: { yours: Past; theirs: Past | null; rival: string; window: Window; months: string[] }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [at, setAt] = useState<number | null>(null)
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])

  const height = 340, top = 14, bottom = 28, left = 46, right = 12
  const lines = [...(theirs ? [{ name: rival, values: theirs.growth, className: 'theirs' }] : []), { name: 'Yours', values: yours.growth, className: 'yours' }]
  const all = lines.flatMap((l) => l.values)
  const step = [0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 25, 50, 100].find((s) => (Math.max(...all) - Math.min(...all)) / s <= 6) ?? 500
  const low = Math.floor(Math.min(...all) / step) * step
  const high = Math.ceil(Math.max(...all) / step) * step
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => low + i * step)
  const last = yours.growth.length - 1
  const x = (i: number) => left + (i / last) * (width - left - right)
  const y = (v: number) => top + ((high - v) / (high - low)) * (height - top - bottom)
  /** Point 0 is the end of the month before the first return */
  const month = (i: number) => shift(months[window.start], i - 1)
  const every = width < 480 ? 2 : 1
  const years = Array.from({ length: last + 1 }, (_, i) => i).filter((i) => month(i).endsWith('-12') && Number(month(i).slice(0, 4)) % every === 0 && x(i) < width - 24)
  const euro = (v: number) => `€${Math.round(v * 100).toLocaleString('en')}`
  const move = (clientX: number) => {
    const place = (clientX - box.current!.getBoundingClientRect().left - left) / (width - left - right)
    setAt(Math.min(Math.max(Math.round(place * last), 0), last))
  }

  return (
    <figure className="growth">
      <figcaption>
        <h3>€100 invested at the end of {monthName(month(0))}</h3>
        <p className="compare-key">
          {[...lines].reverse().map((l) => (
            <span key={l.name}><i className={`line-key ${l.className}`} />{l.name} <b>{euro(l.values[at ?? last])}</b></span>
          ))}
          <span aria-live="off">{monthName(month(at ?? last))}</span>
        </p>
      </figcaption>
      <div ref={box} tabIndex={0} role="img" aria-label={`Growth of 100 euro: yours ${euro(yours.growth[last])}${theirs ? `, ${rival} ${euro(theirs.growth[last])}` : ''}. Arrow keys move through the months.`}
        onPointerMove={(e) => move(e.clientX)} onPointerDown={(e) => move(e.clientX)} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
        onKeyDown={(e) => {
          const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
          if (by) { e.preventDefault(); setAt((old) => Math.min(Math.max((old ?? last) + by, 0), last)) }
        }}>
        {width > 0 && (
          <svg width={width} height={height} aria-hidden="true">
            {ticks.map((t) => (
              <g key={t}><line className={Math.abs(t - 1) < 1e-9 ? 'grid start' : 'grid'} x1={left} x2={width - right} y1={y(t)} y2={y(t)} /><text x={left - 8} y={y(t) + 4} textAnchor="end">{euro(t)}</text></g>
            ))}
            {years.map((i) => <text key={i} x={x(i)} y={height - 6} textAnchor="middle">{Number(month(i).slice(0, 4)) + 1}</text>)}
            {lines.map((l) => <path key={l.name} className={l.className} d={`M${l.values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('L')}`} />)}
            {at !== null && <line className="cursor" x1={x(at)} x2={x(at)} y1={top} y2={height - bottom} />}
            {at !== null && lines.map((l) => <circle key={l.name} className={l.className} cx={x(at)} cy={y(l.values[at])} r={4.5} />)}
          </svg>
        )}
      </div>
    </figure>
  )
}

/** Blue in step, red opposite, grey unrelated */
function Correlations({ matrix, names, colors }: { matrix: (number | null)[][]; names: string[]; colors: string[] }) {
  return (
    <div className="scroll">
      <table className="correlations">
        <thead><tr><td />{names.map((n, i) => <th key={n} scope="col" title={n}><i style={{ background: colors[i] }} /><span className="sr">{n}</span></th>)}</tr></thead>
        <tbody>
          {matrix.map((row, i) => (
            <tr key={names[i]}>
              <th scope="row"><span className="named"><i style={{ background: colors[i] }} />{names[i]}</span></th>
              {row.map((value, j) => {
                if (i === j || value === null) return <td key={j} className="self">{i === j ? '' : '–'}</td>
                const strength = Math.round(Math.abs(value) * 100)
                return (
                  <td key={j} title={`${names[i]} and ${names[j]}: ${value.toFixed(2)}`}
                    style={{ background: `color-mix(in oklab, ${value > 0 ? '#1757ac' : '#a82e2f'} ${strength}%, var(--neutral))`, color: strength > 74 ? '#fff' : 'var(--ink)' }}>
                    {value.toFixed(1).replace('-0.0', '0.0').replace('-', '−')}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
