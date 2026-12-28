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

/** Centres for labels of a given size: as close as possible to where they belong, without overlapping. */
export function spread(centres: number[], sizes: number[], length: number): number[] {
  const room = (i: number) => (sizes[i] + sizes[i + 1]) / 2
  const last = centres.length - 1
  const forward = (from: number[]) => {
    const at = [...from]
    for (let i = 0; i <= last; i++) at[i] = Math.max(at[i], i ? at[i - 1] + room(i - 1) : sizes[0] / 2)
    return at
  }
  const backward = (from: number[]) => {
    const at = [...from]
    for (let i = last; i >= 0; i--) at[i] = Math.min(at[i], i < last ? at[i + 1] - room(i) : length - sizes[i] / 2)
    return at
  }
  // One pushes everything right, the other left; halfway keeps a crowd centred on its place
  const right = backward(forward(centres))
  const left = forward(backward(centres))
  return centres.map((_, i) => (right[i] + left[i]) / 2)
}
