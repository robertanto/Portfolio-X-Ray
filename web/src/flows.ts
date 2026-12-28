import type { Analysis, BreakdownName, Position } from './api'

export type View = Extract<BreakdownName, 'country' | 'currency' | 'asset_class' | 'equity_sector'>
export type Link = { source: number; target: number; weight: number }
export type Target = { label: string; special: boolean; reference: number | null }

export const REST = 'Everything else'
const MISSING: Record<View, string> = {
  country: 'No country', currency: 'No currency data', asset_class: 'No data', equity_sector: 'Not equities',
}

/**
 * Where each position's money goes, as shares of the whole portfolio.
 *
 * The analysis belongs to the weights it was made with. A fund's own mix doesn't depend on
 * its weight, so each flow is rescaled to the current weight: the picture follows a drag
 * without waiting for the server.
 */
export function buildFlows(analysis: Analysis, analysed: Position[], positions: Position[], labels: string[], view: View, most: number) {
  const analysedWeight: Record<string, number> = {}
  analysis.labels.forEach((name, i) => { analysedWeight[name] = (analysedWeight[name] ?? 0) + (analysed[i]?.weight ?? 0) })

  const share = view === 'equity_sector' ? analysis.equity : 1
  const entries = analysis.breakdowns[view]
  const shown = entries.length > most ? entries.slice(0, most - 1) : entries
  const targets: Target[] = shown.map((e) => ({ label: e.label, special: false, reference: share === 1 ? e.reference : null }))
  const indexOf = (label: string) => {
    const found = targets.findIndex((t) => t.label === label)
    if (found >= 0) return found
    return targets.push({ label, special: true, reference: null }) - 1
  }
  const mix: Record<string, Map<number, number>> = {}
  entries.forEach((entry, i) => {
    const target = i < shown.length ? i : indexOf(REST)
    for (const [fund, weight] of Object.entries(entry.funds)) {
      if (weight <= 0 || !analysedWeight[fund]) continue
      const flows = (mix[fund] ??= new Map())
      flows.set(target, (flows.get(target) ?? 0) + (weight * share) / analysedWeight[fund])
    }
  })

  const links: Link[] = []
  positions.forEach(({ weight }, source) => {
    if (weight <= 0) return
    const name = labels[source]
    const flows = mix[name]
    const placed = flows ? [...flows.values()].reduce((a, b) => a + b, 0) : 0
    const fit = placed > 1 ? 1 / placed : 1
    flows?.forEach((part, target) => links.push({ source, target, weight: part * fit * weight }))
    if (1 - placed > 0.002) {
      const loaded = analysis.breakdowns.asset_class.some((e) => e.funds[name] > 0)
      const label = loaded ? MISSING[view] : analysedWeight[name] ? 'Couldn’t be loaded' : 'Loading…'
      links.push({ source, target: indexOf(label), weight: (1 - placed) * weight })
    }
  })
  const sizes = targets.map((_, t) => links.reduce((sum, l) => (l.target === t ? sum + l.weight : sum), 0))
  return { targets, links, sizes }
}

export type Snapshot = { analysis: Analysis; positions: Position[] }

/** The size of every exposure in a portfolio, by label, measured the same way as the picture. */
export function exposures({ analysis, positions }: Snapshot, view: View): Record<string, number> {
  const { targets, sizes } = buildFlows(analysis, positions, positions, analysis.labels, view, Infinity)
  return Object.fromEntries(targets.map((t, i) => [t.label, sizes[i]]))
}

/**
 * Centres for labels of a given size: the least total movement (squared) from where they belong
 * that keeps them in order and apart. Labels that would collide are pooled around their average.
 */
export function spread(centres: number[], sizes: number[], length: number): number[] {
  const offsets = sizes.map((size, i) => sizes.slice(0, i).reduce((a, b) => a + b, 0) + size / 2)
  const pools: { sum: number; count: number }[] = []
  centres.forEach((centre, i) => {
    pools.push({ sum: centre - offsets[i], count: 1 })
    while (pools.length > 1) {
      const [above, below] = pools.slice(-2)
      if (above.sum / above.count <= below.sum / below.count) break
      pools.splice(-2, 2, { sum: above.sum + below.sum, count: above.count + below.count })
    }
  })
  const most = Math.max(length - sizes.reduce((a, b) => a + b, 0), 0)
  return pools
    .flatMap(({ sum, count }) => Array<number>(count).fill(Math.min(Math.max(sum / count, 0), most)))
    .map((start, i) => start + offsets[i])
}
