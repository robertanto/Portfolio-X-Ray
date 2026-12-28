import { useState, type FormEvent } from 'react'
import type { Position } from './api'
import { positionColor, type Colors } from './format'

const ASSET_CLASSES = [
  ['Liquidità', 'Cash'], ['Commodity', 'Commodity'], ['Crypto', 'Crypto'],
  ['Equity', 'Equity'], ['Bond', 'Bond'], ['Other', 'Other'],
]
/** Weights are fractions; four decimals of a percent avoids 28.999999999999996 */
const toPercent = (weight: number) => +(weight * 100).toFixed(4)
const toWeight = (value: number) => +(value / 100).toFixed(6)

type Props = {
  positions: Position[]
  labels: string[]
  colors: Colors
  onChange: (positions: Position[]) => void
}

export function Editor({ positions, labels, colors, onChange }: Props) {
  const total = toPercent(positions.reduce((sum, p) => sum + p.weight, 0))
  const update = (index: number, change: Partial<Position>) =>
    onChange(positions.map((p, i) => (i === index ? { ...p, ...change } : p)))
  /** To two decimals, with the rounding difference on the largest position so the total is exactly 100% */
  const scale = () => {
    const scaled = positions.map((p) => +((toPercent(p.weight) / total) * 100).toFixed(2))
    scaled[scaled.indexOf(Math.max(...scaled))] += 100 - scaled.reduce((a, b) => a + b, 0)
    onChange(positions.map((p, i) => ({ ...p, weight: toWeight(scaled[i]) })))
  }

  return (
    <>
      <ul className="positions">
        {positions.map((p, i) => {
          const label = labels[i] ?? p.name ?? 'Loading…'
          return (
            <li key={`${p.url ?? p.name}-${i}`}>
              <div className="position-head">
                <i style={{ background: positionColor(colors, label) }} />
                {p.url ? <a href={p.url} target="_blank" rel="noreferrer" title="Open the fund’s page">{label}</a> : <span>{label}</span>}
                <WeightInput label={label} value={toPercent(p.weight)} onChange={(v) => update(i, { weight: toWeight(v) })} />
              </div>
              <div className="position-tools">
                <input type="range" min={0} max={100} step={0.5} value={toPercent(p.weight)} aria-label={`${label} weight`}
                  onChange={(e) => update(i, { weight: toWeight(+e.target.value) })} />
                <input className="currency" value={p.currency ?? ''} maxLength={3} placeholder={p.url ? 'Hedge' : 'Curr.'}
                  aria-label={p.url ? `Currency ${label} is hedged to` : `Currency of ${label}`}
                  title={p.url ? 'If this ETF is currency-hedged, the currency it’s hedged to (e.g. EUR). Otherwise leave empty.' : 'Its currency, e.g. EUR'}
                  onChange={(e) => update(i, { currency: e.target.value.toUpperCase().replace(/[^A-Z]/g, '') || undefined })} />
                <button className="remove" aria-label={`Remove ${label}`} title="Remove" onClick={() => onChange(positions.filter((_, j) => j !== i))}>
                  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
                </button>
              </div>
            </li>
          )
        })}
      </ul>
      <p className="total" data-off={total !== 100}>
        <span>Total</span>
        {total !== 100 && total > 0 && <button onClick={scale}>Scale to 100%</button>}
        <b>{+total.toFixed(2)}%</b>
      </p>
      <AddPosition onAdd={(p) => onChange([...positions, p])} />
    </>
  )
}

/** Keeps what's being typed ("12.") until it is a number again. */
function WeightInput({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  return (
    <span className="weight">
      <input inputMode="decimal" aria-label={`${label} weight in percent`} value={draft ?? String(value)}
        onFocus={(e) => e.target.select()}
        onChange={(e) => {
          setDraft(e.target.value)
          const number = Number(e.target.value.replace(',', '.'))
          if (e.target.value.trim() && number >= 0 && number <= 1000) onChange(number)
        }}
        onBlur={() => setDraft(null)} />%
    </span>
  )
}

function AddPosition({ onAdd }: { onAdd: (position: Position) => void }) {
  const [kind, setKind] = useState<'etf' | 'other' | null>(null)
  const [error, setError] = useState('')

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const text = (name: string) => String(data.get(name) ?? '').trim()
    if (kind === 'etf') {
      const url = text('url')
      if (!/^https:\/\/[^/]*(ishares\.com|blackrock\.com|amundietf|etf\.dws\.com|vanguard)/i.test(url)) {
        setError('Paste the address of the ETF’s page on the iShares, Amundi or Xtrackers site, starting with https://')
        return
      }
      onAdd({ url, weight: 0.05 })
    } else {
      onAdd({ name: text('name'), asset_class: text('asset_class'), weight: 0.05 })
    }
    setKind(null)
    setError('')
  }

  if (!kind) {
    return (
      <div className="add">
        <button onClick={() => setKind('etf')}>Add an ETF</button>
        <button onClick={() => setKind('other')}>Add another asset</button>
      </div>
    )
  }
  return (
    <form className="add-form" onSubmit={submit}>
      {kind === 'etf' ? (
        <label className="field"><span>ETF page address</span><input id="add-url" name="url" type="url" required autoFocus placeholder="https://www.blackrock.com/…" /></label>
      ) : (
        <>
          <label className="field"><span>Name</span><input id="add-name" name="name" required autoFocus placeholder="Savings account" /></label>
          <label className="field"><span>Type</span><select id="add-type" name="asset_class">{ASSET_CLASSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        </>
      )}
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="add">
        <button className="primary">Add at 5%</button>
        <button type="button" onClick={() => { setKind(null); setError('') }}>Cancel</button>
      </div>
    </form>
  )
}
