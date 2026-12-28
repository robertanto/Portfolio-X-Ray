import type { Asset, Market, Position } from './api'

/** Same as the server's asset_key: what a position is, whatever its weight */
export const keyOf = (p: Position) => p.url || [p.name, p.asset_class, p.currency].map((v) => v || '').join('|')

type Part = { key: string; asset: Asset; weight: number }

/** The positions the market data covers, with equal ones merged and weights adding up to 1 */
function partsOf(positions: Position[], market: Market): Part[] {
  const weights = new Map<string, number>()
  for (const p of positions) if (p.weight > 0 && market.assets[keyOf(p)]) weights.set(keyOf(p), (weights.get(keyOf(p)) ?? 0) + p.weight)
  const total = [...weights.values()].reduce((a, b) => a + b, 0)
  return [...weights].map(([key, weight]) => ({ key, asset: market.assets[key], weight: weight / total }))
}

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)

/** Average of the known values, weighted; null if none is known */
function average(parts: Part[], value: (a: Asset) => number | null): number | null {
  const known = parts.filter((p) => value(p.asset) !== null)
  return known.length ? sum(known.map((p) => p.weight * value(p.asset)!)) / sum(known.map((p) => p.weight)) : null
}

// --- Fundamentals

/** A fund's P/E or P/B, borrowed from the index it is valued like if it publishes none */
export const ratio = (asset: Asset, market: Market, name: 'pe' | 'pb') =>
  asset[name] ?? (asset.valued_like ? market.assets[asset.valued_like]?.[name] ?? null : null)

export type Figure = 'pe' | 'pb' | 'yield' | 'duration' | 'coupon' | 'ter'
/** atLeast: some funds don't publish their costs, so ter is only part of them */
export type Fundamentals = Record<Figure, number | null> & { atLeast: boolean }

export function fundamentals(positions: Position[], market: Market): Fundamentals {
  const parts = partsOf(positions, market)
  const equities = parts.filter((p) => p.asset.kind === 'equity')
  const bonds = parts.filter((p) => p.asset.kind === 'bond')
  // Prices add up and so do profits, but their ratios don't: average the inverse
  const combined = (name: 'pe' | 'pb') => {
    const inverse = average(equities, (a) => { const r = ratio(a, market, name); return r ? 1 / r : null })
    return inverse ? 1 / inverse : null
  }
  const funds = parts.filter((p) => p.key.startsWith('http'))
  const known = funds.filter((p) => p.asset.ter !== null)
  return {
    pe: combined('pe'),
    pb: combined('pb'),
    yield: average(bonds, (a) => a.yield),
    duration: average(bonds, (a) => a.duration),
    coupon: average(bonds, (a) => a.coupon),
    // Of the whole portfolio: what you hold directly costs nothing to run
    ter: known.length || !funds.length ? sum(known.map((p) => p.weight * p.asset.ter!)) : null,
    atLeast: known.length < funds.length,
  }
}
