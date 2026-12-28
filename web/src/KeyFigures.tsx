import { shortPercent } from './format'
import { commonWindow, expected, fundamentals, risk, type Assumptions } from './numbers'
import { totalCost, type NumbersProps } from './Value'

/** The figures that answer a drag, next to the bar. Details are further down. */
export function KeyFigures({ market, positions, before, rival, assumptions }: Omit<NumbersProps, 'labels' | 'colors'> & { assumptions: Assumptions }) {
  const window = commonWindow([positions, rival.positions, ...(before ? [before] : [])], market)
  const of = (p: typeof positions) => {
    const past = window && risk(p, market, window)
    const next = expected(p, market, assumptions)
    return {
      next, past, value: fundamentals(p, market),
      sharpe: next !== null && past && past.volatility > 0 && market.cash_rate !== null ? (next - market.cash_rate) / past.volatility : null,
    }
  }
  const [yours, theirs, was] = [of(positions), of(rival.positions), before && of(before)]
  type Of = typeof yours
  const figures: [string, string, (o: Of) => string | null][] = [
    ['#expected', 'Expected return', (o) => (o.next === null ? null : shortPercent(o.next))],
    ['#risk', 'Volatility', (o) => (o.past ? shortPercent(o.past.volatility) : null)],
    ['#risk', 'Worst fall', (o) => (o.past ? shortPercent(o.past.worst).replace('-', '−') : null)],
    ['#expected', 'Expected Sharpe', (o) => (o.sharpe === null ? null : o.sharpe.toFixed(2).replace('-', '−'))],
    ['#value', 'P/E', (o) => (o.value.pe === null ? null : o.value.pe.toFixed(1))],
    ['#value', 'Costs', (o) => totalCost(o.value)],
  ]
  return (
    <ul className="key-figures" aria-label="Key figures">
      {figures.map(([href, name, show]) => {
        const [now, then, other] = [show(yours), was && show(was), show(theirs)]
        return (
          <li key={name}>
            <a href={href}>{name}</a>
            <b>{now ?? '–'}</b>
            <small>{then && then !== now ? `was ${then}` : other ? `${rival.name} ${other}` : ' '}</small>
          </li>
        )
      })}
    </ul>
  )
}
