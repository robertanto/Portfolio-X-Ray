import type { Position } from './api'

/** Weights are fractions; rounding avoids 28.999999999999996 */
export const toPercent = (weight: number) => +(weight * 100).toFixed(4)
export const toWeight = (value: number) => +(value / 100).toFixed(6)
export const totalOf = (positions: Position[]) => toPercent(positions.reduce((sum, p) => sum + p.weight, 0))

/** Resize the given positions to add up to `target` percent, keeping their proportions. */
function fit(positions: Position[], indexes: number[], target: number): Position[] {
  const total = indexes.reduce((sum, i) => sum + toPercent(positions[i].weight), 0)
  if (total <= 0) return positions
  const sizes = indexes.map((i) => +((toPercent(positions[i].weight) / total) * target).toFixed(2))
  // Two decimals each; the largest takes the rounding difference
  sizes[sizes.indexOf(Math.max(...sizes))] += target - sizes.reduce((a, b) => a + b, 0)
  return positions.map((p, i) => (indexes.includes(i) ? { ...p, weight: toWeight(Math.max(sizes[indexes.indexOf(i)], 0)) } : p))
}

export const scaleTo100 = (positions: Position[]) => fit(positions, positions.map((_, i) => i), 100)

/** Where a changed weight comes from or goes to: all the others, nowhere, or one other position */
export type Balance = 'all' | 'none' | number

/** Set one weight, balancing it against the others so the total stays the same (unless 'none'). */
export function setWeight(positions: Position[], index: number, value: number, balance: Balance): Position[] {
  if (typeof balance === 'number') {
    const both = toPercent(positions[index].weight + positions[balance].weight)
    const mine = Math.min(Math.max(value, 0), both)
    return positions.map((p, i) => (i === index ? { ...p, weight: toWeight(mine) } : i === balance ? { ...p, weight: toWeight(both - mine) } : p))
  }
  const next = positions.map((p, i) => (i === index ? { ...p, weight: toWeight(value) } : p))
  if (balance === 'none' || value > 100) return next
  return fit(next, next.map((_, i) => i).filter((i) => i !== index), 100 - value)
}

/** Take a position out, handing its weight over in the same way. */
export const removeAt = (positions: Position[], index: number, balance: Balance) =>
  (balance === 'none' ? positions : setWeight(positions, index, 0, balance)).filter((_, i) => i !== index)

/** Move weight across the line between a position and the next one. */
export function moveBetween(positions: Position[], index: number, weight: number): Position[] {
  const after = positions[index + 1]
  const both = positions[index].weight + (after?.weight ?? Infinity)
  const mine = toWeight(Math.min(Math.max(weight, 0), both) * 100)
  return positions.map((p, i) =>
    i === index ? { ...p, weight: mine } : i === index + 1 ? { ...p, weight: +(both - mine).toFixed(6) } : p,
  )
}
