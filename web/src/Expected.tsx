import { useEffect, useState } from 'react'
import { WORLD_NAME } from './api'
import { positionColor, shortPercent } from './format'
import { DEFAULTS, estimate, expected, keyOf, type Assumptions, type Estimate } from './numbers'
import { recall, remember } from './storage'
import type { NumbersProps } from './Value'

const STORED = 'assumptions'

/** Kept in this browser: they are opinions about assets, not part of a portfolio */
export function useAssumptions() {
  const [assumptions, setAssumptions] = useState<Assumptions>(() => {
    try {
      const saved = JSON.parse(recall(STORED) ?? '')
      const own = Object.entries(saved.own ?? {}).filter(([, v]) => Number.isFinite(v)) as [string, number][]
      return { inflation: Number.isFinite(saved.inflation) ? saved.inflation : DEFAULTS.inflation, own: Object.fromEntries(own) }
    } catch {
      return DEFAULTS
    }
  })
  useEffect(() => remember(STORED, JSON.stringify(assumptions)), [assumptions])
  return [assumptions, setAssumptions] as const
}

const explain = ({ steps, note }: Estimate) =>
  [steps.map((s, i) => `${s.value < 0 ? '− ' : i ? '+ ' : ''}${shortPercentOf(s.value)} ${s.label}`).join(' '), note].filter(Boolean).join('. ')
/** Two decimals only when one would hide the figure, as with a 0.07% cost */
const shortPercentOf = (value: number) => (Math.abs(value) < 0.01 ? `${+(Math.abs(value) * 100).toFixed(2)}%` : shortPercent(Math.abs(value)))

export function Expected({ market, positions, labels, colors, before, rival, assumptions, onAssume }: NumbersProps & {
  assumptions: Assumptions
  onAssume: (next: Assumptions) => void
}) {
  const yours = expected(positions, market, assumptions)
  const was = before && expected(before, market, assumptions)
  const theirs = expected(rival.positions, market, assumptions)
  const rows = [...new Map(positions.map((p, i) => [keyOf(p), labels[i]]))].filter(([key]) => market.assets[key])
  const unknown = rows.filter(([key]) => !estimate(key, market, assumptions))
  const changed = Object.keys(assumptions.own).length > 0 || assumptions.inflation !== DEFAULTS.inflation
  const set = (key: string, value: number | null) => {
    const { [key]: _, ...own } = assumptions.own
    onAssume({ ...assumptions, own: value === null ? own : { ...own, [key]: value } })
  }
  if (yours === null) return <p className="empty">There’s nothing here to base an estimate on.</p>

  return (
    <>
      <p className="lead">
        Roughly <b>{shortPercent(yours)}</b> a year, or <b>{shortPercent((1 + yours) / (1 + assumptions.inflation) - 1)}</b> after inflation
        {was !== null && shortPercent(was) !== shortPercent(yours) && <> (before your changes: {shortPercent(was)})</>}.
        {theirs !== null && <> {rival.name}: {shortPercent(theirs)}.</>}
        {' '}This is a guess for ten years or more. It says almost nothing about next year.
      </p>
      <div className="scroll">
        <table className="figures guesses">
          <thead><tr><td /><th scope="col">Per year</th><th scope="col">Where it comes from</th></tr></thead>
          <tbody>
            {rows.map(([key, label]) => {
              const guess = estimate(key, market, assumptions)
              return (
                <tr key={key}>
                  <th scope="row"><span className="named"><i style={{ background: positionColor(colors, label) }} />{label}</span></th>
                  <td><PercentInput label={`Expected return of ${label}`} value={guess?.value ?? null} onChange={(v) => set(key, v)} /></td>
                  <td>
                    {guess ? explain(guess) : 'No data. Type your own number.'}
                    {guess?.own && <button className="plain" onClick={() => set(key, null)}>Use the estimate</button>}
                  </td>
                </tr>
              )
            })}
            <tr>
              <th scope="row">Inflation</th>
              <td><PercentInput label="Inflation" value={assumptions.inflation} onChange={(v) => onAssume({ ...assumptions, inflation: v ?? DEFAULTS.inflation })} /></td>
              <td>The European Central Bank aims for 2%.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div className="notes">
        <p>
          Shares earn their profits: E/P, the inverse of P/E, is a rough return before inflation. It’s averaged with {WORLD_NAME}’s,
          because a fund at the peak of its profits looks cheaper than it is. Bonds earn their yield. Exchange rates are assumed not to move.
        </p>
        {unknown.length > 0 && <p>The total leaves out what has no estimate.</p>}
      </div>
      {changed && <button className="more" onClick={() => onAssume(DEFAULTS)}>Reset all to the estimates</button>}
    </>
  )
}

/** Applies on Enter or on leaving the field, so a half-typed number isn't used */
function PercentInput({ label, value, onChange }: { label: string; value: number | null; onChange: (value: number | null) => void }) {
  const shown = value === null ? '' : String(+(value * 100).toFixed(1))
  const [text, setText] = useState(shown)
  useEffect(() => setText(shown), [shown])
  const apply = () => {
    if (text === shown) return
    const typed = Number(text.replace(',', '.'))
    if (!text.trim()) onChange(null)
    else if (Number.isFinite(typed) && Math.abs(typed) <= 50) onChange(+(typed / 100).toFixed(4))
    setText(shown)
  }
  return (
    <span className="percent-input">
      <input aria-label={`${label}, percent per year`} inputMode="decimal" value={text}
        onChange={(e) => setText(e.target.value)} onBlur={apply} onKeyDown={(e) => { if (e.key === 'Enter') apply() }} />%
    </span>
  )
}
