import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import type { Analysis, Position } from './api'
import { buildFlows, exposures, spread, type Snapshot, type View } from './flows'
import { company, display, points, positionColor, shortPercent, type Colors } from './format'
import { recall, remember } from './storage'
import { TOUCH } from './touch'
import { moveBetween, toPercent } from './weights'

const VIEWS: { name: View; label: string }[] = [
  { name: 'country', label: 'Countries' },
  { name: 'currency', label: 'Currencies' },
  { name: 'asset_class', label: 'Asset classes' },
  { name: 'equity_sector', label: 'Sectors' },
]
const GAP = 3

/** The part of the headline after the number */
function sentence(view: View, label: string) {
  if (view === 'country') return `is in ${/^(United|Nether|Philipp|Cayman)/.test(label) ? 'the ' : ''}${label}`
  if (view === 'asset_class') return `is in ${{ Equity: 'stocks', Bond: 'bonds', Commodity: 'commodities', Crypto: 'crypto' }[label] ?? display(label).toLowerCase()}`
  if (view === 'equity_sector') return `is in ${label} stocks`
  return label.length === 3 ? `is held in ${label}` : `has ${label.toLowerCase()}`
}

const shorten = (name: string) => name.replace(/^(iShares|Amundi|Xtrackers|Vanguard) (Core )?/, '')

type Change = { label: string; before: number; after: number }
type Props = {
  analysis: Analysis
  /** The positions that the analysis was made with */
  analysed: Position[]
  positions: Position[]
  labels: string[]
  colors: Colors
  /** The portfolio as it was opened, once it has been changed */
  before: Snapshot | null
  comparedWith: string | null
  selected: number | null
  onSelect: (index: number | null) => void
  /** `step` marks the start of a change, for undo */
  onChange: (positions: Position[], step: boolean) => void
  /** The open position's card, given what the changes so far have done */
  card: (effect: ReactNode) => ReactNode
}

type Active = { side: 'source' | 'target'; index: number } | null

/** The portfolio as one bar, flowing into what it holds. The lines between positions can be dragged. */
export function Portfolio({ analysis, analysed, positions, labels, colors, before, comparedWith, selected, onSelect, onChange, card }: Props) {
  const [view, setView] = useState<View>('country')
  const [active, setActive] = useState<Active>(null)
  const [moving, setMoving] = useState<number | null>(null)
  const [taught, setTaught] = useState(() => recall('dragged') === 'yes')
  const drag = useRef<{ from: number; start: Position[]; scale: number; moved: boolean } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const press = (e: globalThis.PointerEvent) => { if (!(e.target as Element).closest('.tag.target')) setActive(null) }
    addEventListener('pointerdown', press)
    return () => removeEventListener('pointerdown', press)
  }, [])

  const phone = width < 700
  const most = phone ? 7 : 9
  const height = Math.max(phone ? 540 : 500, positions.length * (phone ? 64 : 42))
  // Left to right: names, the portfolio bar, the flows, the exposure bar, names
  const names = phone ? Math.min(118, width * 0.32) : Math.min(290, width * 0.27)
  const bar = { x: names, width: phone ? 34 : 58 }
  const end = { x: width - (phone ? Math.min(112, width * 0.31) : Math.min(260, width * 0.25)), width: 12 }

  const { targets, links, sizes } = useMemo(
    () => buildFlows(analysis, analysed, positions, labels, view, most),
    [analysis, analysed, positions, labels, view, most],
  )
  const was = useMemo(() => (before ? exposures(before, view) : null), [before, view])
  const changes: Change[] = was
    ? targets.map((t, i) => ({ label: t.label, before: was[t.label] ?? 0, after: sizes[i], special: t.special }))
      .filter((c) => !c.special && shortPercent(c.after) !== shortPercent(c.before))
      .sort((a, b) => Math.abs(b.after - b.before) - Math.abs(a.after - a.before))
    : []

  const total = positions.reduce((sum, p) => sum + p.weight, 0)
  const full = Math.max(total, 1)
  const place = (weights: number[]) => {
    const scale = Math.max(height - GAP * (weights.length - 1), 1) / full
    let at = 0
    return { scale, nodes: weights.map((w) => { const node = { at, size: w * scale }; at += w * scale + GAP; return node }) }
  }
  const sources = place(positions.map((p) => p.weight))
  const ends = place(sizes)

  const outAt = sources.nodes.map((n) => n.at)
  const inAt = ends.nodes.map((n) => n.at)
  const left = bar.x + bar.width
  const mid = (left + end.x) / 2
  const ribbons = [...links].sort((a, b) => a.source - b.source || a.target - b.target).map((l) => {
    const [a, b] = [outAt[l.source], inAt[l.target]]
    const [sizeA, sizeB] = [l.weight * sources.scale, l.weight * ends.scale]
    outAt[l.source] += sizeA
    inAt[l.target] += sizeB
    return { ...l, d: `M${left},${a}C${mid},${a} ${mid},${b} ${end.x},${b}L${end.x},${b + sizeB}C${mid},${b + sizeB} ${mid},${a + sizeA} ${left},${a + sizeA}Z` }
  })

  const lit = (l: { source: number; target: number }) => !active || l[active.side] === active.index
  const connected = (side: 'source' | 'target', i: number) => !active || (active.side === side ? active.index === i : links.some((l) => l[side] === i && lit(l)))
  const labelsAt = (nodes: { at: number; size: number }[], least: number) => {
    const size = Math.min(least, height / Math.max(nodes.length, 1))
    return spread(nodes.map((n) => n.at + n.size / 2), nodes.map(() => size), height)
  }
  const sourceAt = labelsAt(sources.nodes, phone ? 64 : 40)
  const endAt = labelsAt(ends.nodes, phone ? 62 : 38)
  const centre = (n: { at: number; size: number }) => n.at + n.size / 2

  const best = targets.reduce((top, t, i) => (!t.special && (top < 0 || sizes[i] > sizes[top]) ? i : top), -1)
  const focus = active?.side === 'target' && !targets[active.index]?.special ? active.index : best

  const lines = positions.flatMap((_, i) => (i < positions.length - 1 || total < 0.9995 ? [i] : []))
  const lineAt = (i: number) => sources.nodes[i].at + sources.nodes[i].size + GAP / 2
  // Room to the nearest other line: small holdings sit close together
  const roomAt = (i: number) => Math.min(...lines.filter((o) => o !== i).map((o) => Math.abs(lineAt(o) - lineAt(i))), 24)
  /** The line with the most to move, for the first-time hint */
  const teach = lines.reduce((top, i) => {
    const both = (n: number) => Math.min(positions[n].weight, positions[n + 1]?.weight ?? 0)
    return top < 0 || both(i) > both(top) ? i : top
  }, -1)

  const beginDrag = (event: PointerEvent<HTMLElement>, index: number) => {
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { from: event.clientY, start: positions, scale: sources.scale, moved: false }
    setMoving(index)
    onSelect(null)
    setActive(null)
  }
  const moveDrag = (event: PointerEvent<HTMLElement>, index: number) => {
    if (!drag.current) return
    const { from, start, scale, moved } = drag.current
    const distance = event.clientY - from
    if (!moved && Math.abs(distance) < 3) return
    // Whole half percents, which is what people mean
    onChange(moveBetween(start, index, Math.round((start[index].weight + distance / scale) * 200) / 200), !moved)
    drag.current.moved = true
  }
  const learned = () => { setTaught(true); remember('dragged', 'yes') }
  const endDrag = () => {
    if (drag.current?.moved) learned()
    drag.current = null
    setMoving(null)
  }
  const nudge = (event: KeyboardEvent, index: number) => {
    const by = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key]
    if (!by) return
    event.preventDefault()
    learned()
    onChange(moveBetween(positions, index, positions[index].weight + by * (event.shiftKey ? 0.05 : 0.005)), true)
  }

  const trace = () => {
    if (!active) return comparedWith && view !== 'equity_sector' ? `Small figures: difference from ${comparedWith}, in points.` : TOUCH ? 'Tap a name on the right to follow its money, or a holding to edit it.' : 'Point at a name to follow its money. Select a holding to edit it.'
    const own = links.filter(lit).sort((a, b) => b.weight - a.weight)
    const other = (l: (typeof own)[number]) => (active.side === 'source' ? display(targets[l.target].label) : labels[l.source])
    const parts = own.slice(0, 4).map((l) => `${other(l)} ${shortPercent(l.weight)}`)
    return `${active.side === 'source' ? labels[active.index] : display(targets[active.index]?.label ?? '')}: ${parts.join(', ')}${own.length > 4 ? ` and ${own.length - 4} more` : ''}`
  }
  const hover = (side: 'source' | 'target', index: number) => ({
    onPointerEnter: () => !drag.current && setActive({ side, index }),
    // Lifting a finger also counts as leaving; the effect above clears it at the next tap
    onPointerLeave: (e: PointerEvent) => { if (e.pointerType !== 'touch' || side === 'source') setActive(null) },
    onFocus: () => setActive({ side, index }),
    onBlur: () => setActive(null),
  })
  const stock = analysis.breakdowns.stock[0]
  const effect = changes.length > 0 && (
    <>{changes.slice(0, 3).map((c) => <span key={c.label}>{display(c.label)} {shortPercent(c.before)} → <b>{shortPercent(c.after)}</b></span>)}</>
  )

  return (
    <section className="portfolio" aria-label="Your portfolio">
      <div className="headline">
        <h2>
          {focus >= 0 ? <><strong>{shortPercent(sizes[focus])}</strong> of your portfolio {sentence(view, targets[focus].label)}</> : 'Add a holding to see what’s inside it'}
        </h2>
        {effect ? <p className="effect" aria-live="polite"><span className="lead-in">Your changes:</span>{effect}</p> : (
          <p>
            {analysis.holdings_count.toLocaleString('en')} holdings inside.
            {stock && <> Your largest company is {company(stock.label)}, at {shortPercent(stock.weight * analysis.equity)}.</>}
          </p>
        )}
      </div>

      <div className="switch" role="group" aria-label="Show where your money goes by">
        {VIEWS.map((v) => <button key={v.name} aria-pressed={view === v.name} onClick={() => { setActive(null); setView(v.name) }}>{v.label}</button>)}
      </div>

      <div className="plot" ref={box} data-phone={phone} data-dragging={moving !== null} style={{ height }}>
        {width > 0 && (
          <>
            <svg width={width} height={height} aria-hidden="true">
              <defs>
                {positions.map((_, i) => (
                  <linearGradient key={i} id={`ray-${i}`} gradientUnits="userSpaceOnUse" x1={left} x2={end.x} y1="0" y2="0">
                    <stop offset="0" stopColor={positionColor(colors, labels[i])} stopOpacity="0.95" />
                    <stop offset="0.65" stopColor={positionColor(colors, labels[i])} stopOpacity="0.55" />
                    <stop offset="1" stopColor="var(--glow)" stopOpacity="0.5" />
                  </linearGradient>
                ))}
              </defs>
              {ribbons.map((r) => <path key={`${view}-${r.source}-${targets[r.target].label}`} className="ribbon" d={r.d} fill={`url(#ray-${r.source})`} opacity={lit(r) ? 1 : 0.1} />)}
              {ends.nodes.map((n, i) => <rect key={targets[i].label} className="end" x={end.x} y={n.at} width={end.width} height={Math.max(n.size, 1)} rx={2} opacity={connected('target', i) ? 1 : 0.3} />)}
              {sources.nodes.map((n, i) => <path key={i} className="leader" d={`M${bar.x - 14},${sourceAt[i]}L${bar.x - 3},${centre(n)}`} />)}
              {ends.nodes.map((n, i) => <path key={i} className="leader" d={`M${end.x + end.width + 3},${centre(n)}L${end.x + end.width + 14},${endAt[i]}`} />)}
            </svg>

            {total < 0.9995 && total > 0 && <div className="unassigned" style={{ left: bar.x, width: bar.width, top: lineAt(positions.length - 1) + GAP, bottom: 0 }} />}
            {positions.map((p, i) => (
              <button key={i} className="segment" aria-label={`Edit ${labels[i]}, ${toPercent(p.weight)}%`} tabIndex={-1} data-selected={selected === i} data-dim={!connected('source', i)}
                style={{ left: bar.x, top: sources.nodes[i].at, width: bar.width, height: Math.max(sources.nodes[i].size, 2), background: positionColor(colors, labels[i]) }}
                onClick={() => onSelect(selected === i ? null : i)} {...hover('source', i)} />
            ))}
            {positions.map((p, i) => (
              <button key={i} className="tag source" data-dim={!connected('source', i)} aria-expanded={selected === i} title={labels[i]} data-moving={moving !== null && (i === moving || i === moving + 1)}
                style={{ top: sourceAt[i], left: 0, width: bar.x - 18 }}
                onClick={() => onSelect(selected === i ? null : i)} {...hover('source', i)}>
                <span>{phone ? shorten(labels[i]) : labels[i]}</span>
                <b>{shortPercent(p.weight)}</b>
              </button>
            ))}
            {targets.map((t, i) => sizes[i] > 0.0005 && (
              <button key={t.label} className="tag target" data-dim={!connected('target', i)} data-special={t.special}
                style={{ top: endAt[i], right: 0, width: width - end.x - end.width - 18 }} {...hover('target', i)}>
                <b>{shortPercent(sizes[i])}</b>
                <span>
                  {display(t.label)}
                  {comparedWith
                    ? t.reference !== null && !t.special && <small title={`${comparedWith}: ${shortPercent(t.reference)}`}>{points(sizes[i] - t.reference)}</small>
                    : changes.some((c) => c.label === t.label) && <small>was {shortPercent(was![t.label] ?? 0)}</small>}
                </span>
              </button>
            ))}
            {lines.map((i) => (
              <div key={i} className="handle" role="slider" tabIndex={0} aria-orientation="vertical" data-tight={roomAt(i) < 20}
                aria-label={positions[i + 1] ? `Move money between ${labels[i]} and ${labels[i + 1]}` : `Size of ${labels[i]}`}
                aria-valuemin={0} aria-valuemax={toPercent(positions[i].weight + (positions[i + 1]?.weight ?? 1 - total))} aria-valuenow={toPercent(positions[i].weight)}
                aria-valuetext={`${labels[i]} ${toPercent(positions[i].weight)}%${positions[i + 1] ? `, ${labels[i + 1]} ${toPercent(positions[i + 1].weight)}%` : ''}`}
                style={{ left: bar.x - 5, width: bar.width + 10, top: lineAt(i), height: Math.max(roomAt(i), 8) }}
                onPointerDown={(e) => beginDrag(e, i)} onPointerMove={(e) => moveDrag(e, i)} onPointerUp={endDrag} onPointerCancel={endDrag} onKeyDown={(e) => nudge(e, i)}>
                <i><svg width="10" height="14" viewBox="0 0 10 14" aria-hidden="true"><path d="M2 5l3-3 3 3M2 9l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg></i>
              </div>
            ))}
            {moving !== null && positions[moving] && (
              <div className="bubble" style={{ left: left + 14, maxWidth: width - left - 14, top: Math.min(Math.max(lineAt(moving), 34), height - 34) }}>
                {[moving, moving + 1].filter((i) => positions[i]).map((i) => (
                  <span key={i}><i style={{ background: positionColor(colors, labels[i]) }} /><span>{shorten(labels[i])}</span> <b>{shortPercent(positions[i].weight)}</b></span>
                ))}
              </div>
            )}
            {!taught && moving === null && selected === null && teach >= 0 && (
              <div className="bubble hint" style={{ left: left + 14, top: lineAt(teach) }}>Drag to move money</div>
            )}
            {selected !== null && positions[selected] && (
              <div className="card-place" style={phone ? undefined : { left: left + 14, top: Math.min(Math.max(sourceAt[selected] - 120, 0), Math.max(height - 440, 0)) }}>{card(effect)}</div>
            )}
          </>
        )}
      </div>
      <p className="trace" aria-live="polite">{trace()}</p>
    </section>
  )
}
