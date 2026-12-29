import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { DEMO, type Position, type Start } from './api'
import { positionColor, type Colors } from './format'
import { removeAt, setWeight, toPercent, type Balance } from './weights'

const ASSET_CLASSES = [
  ['Liquidità', 'Cash'], ['Commodity', 'Commodity'], ['Crypto', 'Crypto'],
  ['Equity', 'Equity'], ['Bond', 'Bond'], ['Other', 'Other'],
]

/** A small panel that closes with Escape, its button or a click elsewhere, and gives focus back. */
export function Card({ label, className = '', onClose, children }: { label: string; className?: string; onClose: () => void; children: ReactNode }) {
  const card = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    if (!card.current!.contains(before)) card.current!.focus()
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { close.current(); before?.focus?.() } }
    const press = (e: PointerEvent) => {
      const target = e.target as Element
      // The picture's own buttons switch the card themselves
      if (!card.current?.contains(target) && !target.closest('.tag.source, .segment, [data-opens-card]')) close.current()
    }
    addEventListener('keydown', key)
    addEventListener('pointerdown', press)
    return () => { removeEventListener('keydown', key); removeEventListener('pointerdown', press) }
  }, [])
  return (
    <div ref={card} className={`card ${className}`} role="dialog" aria-label={label} tabIndex={-1}>
      <button className="close" aria-label="Close" onClick={onClose}>
        <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 2l10 10M12 2L2 12" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" /></svg>
      </button>
      {children}
    </div>
  )
}

export function PositionCard({ positions, labels, index, colors, effect, onChange, onClose }: {
  positions: Position[]
  labels: string[]
  index: number
  colors: Colors
  /** What the changes so far have done, shown here because the card may hide the picture */
  effect: ReactNode
  onChange: (positions: Position[]) => void
  onClose: () => void
}) {
  const [balance, setBalance] = useState<Balance>('all')
  const [draft, setDraft] = useState<string | null>(null)
  const position = positions[index]
  const label = labels[index]
  const value = toPercent(position.weight)
  const most = typeof balance === 'number' ? +(value + toPercent(positions[balance].weight)).toFixed(4) : 100
  const set = (next: number) => onChange(setWeight(positions, index, Math.min(Math.max(+next.toFixed(4), 0), most), balance))
  // Applied when done: typing "19" passes through "1", which would squash the others
  const commit = () => {
    const number = Number((draft ?? '').replace(',', '.'))
    if (draft?.trim() && Number.isFinite(number) && number !== value) set(number)
    setDraft(null)
  }

  return (
    <Card label={`Edit ${label}`} onClose={onClose}>
      <h3><i style={{ background: positionColor(colors, label) }} />{label}</h3>
      <div className="stepper">
        <button aria-label="One percent less" disabled={value <= 0} onClick={() => set(value - 1)}>−</button>
        <label>
          <input id="weight" inputMode="decimal" aria-label={`${label} weight in percent`} value={draft ?? String(+value.toFixed(2))}
            onFocus={(e) => e.target.select()} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
            onKeyDown={(e) => { if (e.key === 'Enter') commit() }} />
          <span>%</span>
        </label>
        <button aria-label="One percent more" disabled={value >= most} onClick={() => set(value + 1)}>+</button>
      </div>
      <label className="field">
        <span>Move the money from or to</span>
        <select id="balance" value={String(balance)} onChange={(e) => setBalance(e.target.value === 'all' || e.target.value === 'none' ? e.target.value : Number(e.target.value))}>
          <option value="all">All the others, in proportion</option>
          {positions.map((_, i) => i !== index && <option key={i} value={i}>{labels[i]}</option>)}
          <option value="none">Nowhere: leave the total off</option>
        </select>
      </label>
      {effect && <p className="effect">{effect}</p>}
      <label className="field">
        <span>{position.url ? 'Hedged to (only for currency-hedged ETFs)' : 'Currency'}</span>
        <input id="position-currency" value={position.currency ?? ''} maxLength={3} placeholder={position.url ? 'Not hedged' : 'EUR'}
          onChange={(e) => onChange(positions.map((p, i) => (i === index ? { ...p, currency: e.target.value.toUpperCase().replace(/[^A-Z]/g, '') || undefined } : p)))} />
      </label>
      <div className="card-foot">
        <button onClick={() => { onChange(removeAt(positions, index, balance)); onClose() }}>Remove</button>
        {position.url && !DEMO && <a href={position.url} target="_blank" rel="noreferrer">Fund page</a>}
      </div>
    </Card>
  )
}

export function AddCard({ funds, onAdd, onClose }: {
  /** Set in the demo: choose from these instead of giving an address */
  funds?: Start['funds']
  onAdd: (position: Position) => void
  onClose: () => void
}) {
  const [kind, setKind] = useState<'etf' | 'other'>('etf')
  const [error, setError] = useState('')

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const text = (name: string) => String(data.get(name) ?? '').trim()
    if (kind === 'etf') {
      const url = text('url')
      if (!funds && !/^https:\/\/[^/]*(ishares\.com|blackrock\.com|amundietf|etf\.dws\.com|vanguard)/i.test(url)) {
        setError('Paste the address of the ETF’s page on the iShares, Amundi or Xtrackers site, starting with https://')
        return
      }
      onAdd({ url, weight: 0.05 })
    } else {
      onAdd({ name: text('name'), asset_class: text('asset_class'), weight: 0.05 })
    }
    onClose()
  }

  return (
    <Card label="Add a holding" className="drop" onClose={onClose}>
      <h3>Add a holding</h3>
      <div className="switch" role="group" aria-label="Kind of holding">
        <button aria-pressed={kind === 'etf'} onClick={() => { setKind('etf'); setError('') }}>ETF</button>
        <button aria-pressed={kind === 'other'} onClick={() => { setKind('other'); setError('') }}>Something else</button>
      </div>
      <form onSubmit={submit}>
        {kind === 'etf' && funds ? (
          funds.length > 0
            ? <label className="field"><span>Invented fund</span><select id="add-url" name="url">{funds.map((f) => <option key={f.url} value={f.url}>{f.name}: {f.note}</option>)}</select></label>
            : <p>You already have all the demo’s funds.</p>
        ) : kind === 'etf' ? (
          <label className="field"><span>Address of the ETF’s page</span><input key="url" id="add-url" name="url" type="url" required autoFocus placeholder="https://www.blackrock.com/…" /></label>
        ) : (
          <>
            <label className="field"><span>Name</span><input key="name" id="add-name" name="name" required autoFocus placeholder="Savings account" /></label>
            <label className="field"><span>Type</span><select id="add-type" name="asset_class">{ASSET_CLASSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          </>
        )}
        {error && <p className="alert" role="alert">{error}</p>}
        <button className="primary" disabled={kind === 'etf' && funds?.length === 0}>Add at 5%</button>
        <p className="note">The others shrink to make room.</p>
      </form>
    </Card>
  )
}
