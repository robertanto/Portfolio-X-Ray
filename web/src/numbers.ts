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

// --- Expected returns

export type Assumptions = { inflation: number; own: Record<string, number> }
export const DEFAULTS: Assumptions = { inflation: 0.02, own: {} }

export type Step = { label: string; value: number }
/** An estimate per year before inflation, and the sum it comes from */
export type Estimate = { value: number; steps: Step[]; note: string; own: boolean }

/**
 * A rough guess at the return over ten years or more, from what is known today:
 * equities earn their profits (E/P, which rises with inflation), bonds their yield, cash its
 * rate, and what produces nothing keeps up with inflation at best.
 */
export function estimate(key: string, market: Market, { inflation, own }: Assumptions): Estimate | null {
  const asset = market.assets[key]
  if (!asset) return null
  const guess = suggest(asset, market, inflation)
  if (own[key] !== undefined) return { value: own[key], steps: [], note: guess ? 'Your own number' : '', own: true }
  return guess && { ...guess, value: sum(guess.steps.map((s) => s.value)), own: false }
}

function suggest(asset: Asset, market: Market, inflation: number): { steps: Step[]; note: string } | null {
  const costs = asset.ter ? [{ label: 'costs', value: -asset.ter }] : []
  const prices = { label: 'inflation', value: inflation }
  if (asset.kind === 'equity') {
    const pe = ratio(asset, market, 'pe')
    const world = market.assets[market.world]?.pe
    if (!pe || !world) return null
    // Halfway to the world's: a fund at peak profits looks cheaper than it is
    return { steps: [{ label: 'earnings yield', value: (1 / pe + 1 / world) / 2 }, prices, ...costs], note: '' }
  }
  if (asset.kind === 'bond') {
    if (asset.yield !== null) return { steps: [{ label: 'yield to maturity', value: asset.yield }, ...costs], note: '' }
    if (market.euro_yield === null) return null
    return { steps: [{ label: 'euro government yield, 7 years', value: market.euro_yield }, ...costs], note: 'Its own yield isn’t published' }
  }
  if (asset.kind === 'cash') return market.cash_rate === null ? null : { steps: [{ label: 'euro cash rate', value: market.cash_rate }, ...costs], note: '' }
  return { steps: [prices, ...costs], note: 'It earns nothing itself, so this is only a placeholder' }
}

/** The portfolio's estimate; positions without one are left out */
export function expected(positions: Position[], market: Market, assumptions: Assumptions): number | null {
  const parts = partsOf(positions, market).map((p) => ({ weight: p.weight, guess: estimate(p.key, market, assumptions) })).filter((p) => p.guess)
  return parts.length ? sum(parts.map((p) => p.weight * p.guess!.value)) / sum(parts.map((p) => p.weight)) : null
}
