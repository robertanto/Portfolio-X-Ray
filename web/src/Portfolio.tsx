import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import type { Analysis, Position } from './api'
import { buildFlows, REST, spread, type View } from './flows'
import { company, display, points, positionColor, shortPercent, type Colors } from './format'
import { moveBetween, toPercent } from './weights'

const VIEWS: { name: View; label: string }[] = [
  { name: 'country', label: 'Countries' },
  { name: 'currency', label: 'Currencies' },
  { name: 'asset_class', label: 'Asset classes' },
  { name: 'equity_sector', label: 'Sectors' },
]

/** The part of the headline after the number */
function sentence(view: View, label: string) {
  if (view === 'country') return `is in ${/^(United|Nether|Philipp|Cayman)/.test(label) ? 'the ' : ''}${label}`
  if (view === 'asset_class') return `is in ${{ Equity: 'stocks', Bond: 'bonds', Commodity: 'commodities', Crypto: 'crypto' }[label] ?? display(label).toLowerCase()}`
  if (view === 'equity_sector') return `is in ${label} stocks`
  return label.length === 3 ? `is held in ${label}` : `has ${label.toLowerCase()}`
}

type Props = {
  analysis: Analysis
  /** The positions that the analysis was made with */
  analysed: Position[]
  positions: Position[]
  labels: string[]
  colors: Colors
  comparedWith: string | null
  selected: number | null
  onSelect: (index: number | null) => void
  /** `step` marks the start of a change, for undo */
  onChange: (positions: Position[], step: boolean) => void
  /** The open position's card */
  children: ReactNode
}

type Active = { side: 'source' | 'target'; index: number } | null

/**
 * The portfolio as one bar, flowing into what it holds. The lines between positions can be
 * dragged. It runs left to right on wide screens and top to bottom on phones; everything is
 * laid out along `length` and across `depth`, and only turned at the end.
 */
export function Portfolio({ analysis, analysed, positions, labels, colors, comparedWith, selected, onSelect, onChange, children }: Props) {
  const [view, setView] = useState<View>('country')
  const [active, setActive] = useState<Active>(null)
  const [dragging, setDragging] = useState(false)
  const drag = useRef<{ from: number; start: Position[]; scale: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])

  const tall = width < 760
  const length = tall ? Math.max(520, positions.length * 50) : width
  const depth = tall ? width : 470
  // Across: labels, the portfolio bar, the flows, the exposure bar, labels
  const bar = tall ? { at: Math.min(118, width * 0.32), size: 34 } : { at: 86, size: 46 }
  const end = { at: depth - (tall ? Math.min(112, width * 0.31) : 82), size: 12 }

  const { targets, links, sizes } = useMemo(
    () => buildFlows(analysis, analysed, positions, labels, view, tall ? 7 : 9),
    [analysis, analysed, positions, labels, view, tall],
  )

  const total = positions.reduce((sum, p) => sum + p.weight, 0)
  const full = Math.max(total, 1)
  const gap = 3
  const place = (weights: number[], whole: number) => {
    const scale = Math.max(length - gap * (weights.length - 1), 1) / whole
    let at = 0
    return { scale, nodes: weights.map((w) => { const node = { at, size: w * scale }; at += w * scale + gap; return node }) }
  }
  const sources = place(positions.map((p) => p.weight), full)
  const ends = place(sizes, full)

  const turn = (along: number, across: number) => (tall ? `${across},${along}` : `${along},${across}`)
  const outAt = sources.nodes.map((n) => n.at)
  const inAt = ends.nodes.map((n) => n.at)
  const ribbons = [...links].sort((a, b) => a.source - b.source || a.target - b.target).map((l) => {
    const [a, b] = [outAt[l.source], inAt[l.target]]
    const [sizeA, sizeB] = [l.weight * sources.scale, l.weight * ends.scale]
    outAt[l.source] += sizeA
    inAt[l.target] += sizeB
    const top = bar.at + bar.size
    const mid = (top + end.at) / 2
    return {
      ...l,
      d: `M${turn(a, top)}C${turn(a, mid)} ${turn(b, mid)} ${turn(b, end.at)}L${turn(b + sizeB, end.at)}C${turn(b + sizeB, mid)} ${turn(a + sizeA, mid)} ${turn(a + sizeA, top)}Z`,
    }
  })

  const lit = (l: { source: number; target: number }) => !active || l[active.side] === active.index
  const connected = (side: 'source' | 'target', i: number) => !active || (active.side === side ? active.index === i : links.some((l) => l[side] === i && lit(l)))

  const labelLayout = (nodes: { at: number; size: number }[], least: number) => {
    const size = Math.min(least, length / Math.max(nodes.length, 1))
    const centres = nodes.map((n) => n.at + n.size / 2)
    const at = spread(centres, nodes.map(() => size), length)
    return nodes.map((_, i) => {
      const before = i ? (at[i] - at[i - 1]) / 2 : at[i]
      const after = i < at.length - 1 ? (at[i + 1] - at[i]) / 2 : length - at[i]
      return { at: at[i], centre: centres[i], room: Math.min(2 * Math.min(before, after) - 6, 230) }
    })
  }
  const sourceLabels = labelLayout(sources.nodes, tall ? 47 : 92)
  // Exposures too small to matter in the picture would only crowd it
  const endLabels = labelLayout(ends.nodes, tall ? 54 : 100)

  const best = targets.reduce((top, t, i) => (!t.special && (top < 0 || sizes[i] > sizes[top]) ? i : top), -1)
  const focus = active?.side === 'target' && !targets[active.index]?.special ? active.index : best

  const beginDrag = (event: PointerEvent<HTMLElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = { from: tall ? event.clientY : event.clientX, start: positions, scale: sources.scale }
    onSelect(null)
    setActive(null)
  }
  const moveDrag = (event: PointerEvent<HTMLElement>, index: number) => {
    if (!drag.current) return
    const { from, start, scale } = drag.current
    const moved = ((tall ? event.clientY : event.clientX) - from) / scale
    if (!dragging && Math.abs(moved * scale) < 3) return
    // Whole half percents, which is what people mean
    const next = moveBetween(start, index, Math.round((start[index].weight + moved) * 200) / 200)
    onChange(next, !dragging)
    setDragging(true)
  }
  const endDrag = () => { drag.current = null; setDragging(false) }
  const nudge = (event: KeyboardEvent, index: number) => {
    const by = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key]
    if (!by) return
    event.preventDefault()
    onChange(moveBetween(positions, index, positions[index].weight + by * (event.shiftKey ? 0.05 : 0.005)), true)
  }

  const style = (along: number, across: number) => (tall ? { top: along, left: across } : { left: along, top: across })
  const trace = () => {
    if (!active) return tall ? 'Tap a holding to edit it. Drag the lines between them to move money.' : 'Drag a line between two holdings to move money from one to the other. Select a holding to edit it.'
    const own = links.filter(lit).sort((a, b) => b.weight - a.weight)
    const other = (l: (typeof own)[number]) => (active.side === 'source' ? display(targets[l.target].label) : labels[l.source])
    const parts = own.slice(0, 4).map((l) => `${other(l)} ${shortPercent(l.weight)}`)
    return `${active.side === 'source' ? labels[active.index] : display(targets[active.index]?.label ?? '')}: ${parts.join(', ')}${own.length > 4 ? ` and ${own.length - 4} more` : ''}`
  }
  const hover = (side: 'source' | 'target', index: number) => ({
    onPointerEnter: () => !drag.current && setActive({ side, index }),
    onPointerLeave: () => setActive(null),
    onFocus: () => setActive({ side, index }),
    onBlur: () => setActive(null),
  })
  const stock = analysis.breakdowns.stock[0]

  return (
    <section className="portfolio" aria-label="Your portfolio">
      <div className="headline">
        <h2>
          {focus >= 0 ? <><strong>{shortPercent(sizes[focus])}</strong> of your portfolio {sentence(view, targets[focus].label)}</> : 'Add a holding to see what’s inside it'}
        </h2>
        <p>
          {analysis.holdings_count.toLocaleString('en')} holdings inside.
          {stock && <> Your largest company is {company(stock.label)}, at {shortPercent(stock.weight * analysis.equity)}.</>}
        </p>
      </div>

      <div className="switch" role="group" aria-label="Show where your money goes by">
        {VIEWS.map((v) => <button key={v.name} aria-pressed={view === v.name} onClick={() => { setActive(null); setView(v.name) }}>{v.label}</button>)}
      </div>

      <div className="plot" ref={box} data-tall={tall} data-dragging={dragging} style={{ height: tall ? length : depth }}>
        {width > 0 && (
          <>
            <svg width={width} height={tall ? length : depth} aria-hidden="true">
              <defs>
                {positions.map((_, i) => (
                  <linearGradient key={i} id={`ray-${i}`} gradientUnits="userSpaceOnUse" x1={tall ? bar.at : 0} x2={tall ? end.at : 0} y1={tall ? 0 : bar.at} y2={tall ? 0 : end.at}>
                    <stop offset="0" stopColor={positionColor(colors, labels[i])} stopOpacity="0.95" />
                    <stop offset="0.45" stopColor={positionColor(colors, labels[i])} stopOpacity="0.5" />
                    <stop offset="1" stopColor="var(--glow)" stopOpacity="0.42" />
                  </linearGradient>
                ))}
              </defs>
              {ribbons.map((r) => <path key={`${view}-${r.source}-${targets[r.target].label}`} className="ribbon" d={r.d} fill={`url(#ray-${r.source})`} opacity={lit(r) ? 1 : 0.1} />)}
              {ends.nodes.map((n, i) => (
                <rect key={targets[i].label} className="end" {...rect(tall, n.at, end.at, Math.max(n.size, 1), end.size)} rx={2} opacity={connected('target', i) ? 1 : 0.3} />
              ))}
              {sourceLabels.map((l, i) => <path key={i} className="leader" d={`M${turn(l.at, bar.at - 14)}L${turn(l.centre, bar.at - 3)}`} />)}
              {endLabels.map((l, i) => <path key={i} className="leader" d={`M${turn(l.centre, end.at + end.size + 3)}L${turn(l.at, end.at + end.size + 14)}`} />)}
            </svg>

            {total < 0.9995 && total > 0 && (
              <div className="unassigned" style={{ ...style(sources.nodes.at(-1)!.at + sources.nodes.at(-1)!.size + gap, bar.at), [tall ? 'right' : 'bottom']: undefined, [tall ? 'width' : 'height']: bar.size, [tall ? 'bottom' : 'right']: 0 }} />
            )}
            {positions.map((p, i) => (
              <button key={i} className="segment" aria-label={`Edit ${labels[i]}, ${toPercent(p.weight)}%`} tabIndex={-1} data-selected={selected === i} data-dim={!connected('source', i)}
                style={{ ...style(sources.nodes[i].at, bar.at), [tall ? 'height' : 'width']: Math.max(sources.nodes[i].size, 2), [tall ? 'width' : 'height']: bar.size, background: positionColor(colors, labels[i]) }}
                onClick={() => onSelect(selected === i ? null : i)} {...hover('source', i)} />
            ))}
            {positions.map((p, i) => (
              <button key={i} className="tag source" data-dim={!connected('source', i)} aria-expanded={selected === i} title={labels[i]}
                style={tall ? { top: sourceLabels[i].at, left: 0, width: bar.at - 18 } : { left: sourceLabels[i].at, top: 0, width: sourceLabels[i].room, height: bar.at - 16 }}
                onClick={() => onSelect(selected === i ? null : i)} {...hover('source', i)}>
                <span>{labels[i].replace(/^(iShares|Amundi|Xtrackers|Vanguard) (Core )?/, '')}</span>
                <b>{shortPercent(p.weight)}</b>
              </button>
            ))}
            {targets.map((t, i) => sizes[i] > 0.0005 && (
              <button key={t.label} className="tag target" data-dim={!connected('target', i)} data-special={t.special}
                style={tall ? { top: endLabels[i].at, right: 0, width: width - end.at - end.size - 18 } : { left: endLabels[i].at, top: end.at + end.size + 16, width: endLabels[i].room }}
                {...hover('target', i)}>
                <b>{shortPercent(sizes[i])}</b>
                <span>{display(t.label)}</span>
                {comparedWith && t.reference !== null && t.label !== REST && <small title={`${comparedWith}: ${shortPercent(t.reference)}`}>{points(sizes[i] - t.reference)}</small>}
              </button>
            ))}
            {positions.map((p, i) => (i < positions.length - 1 || total < 0.9995) && (
              <div key={i} className="handle" role="slider" tabIndex={0} aria-orientation={tall ? 'vertical' : 'horizontal'}
                aria-label={positions[i + 1] ? `Move money between ${labels[i]} and ${labels[i + 1]}` : `Size of ${labels[i]}`}
                aria-valuemin={0} aria-valuemax={toPercent(p.weight + (positions[i + 1]?.weight ?? 1 - total))} aria-valuenow={toPercent(p.weight)}
                aria-valuetext={`${labels[i]} ${toPercent(p.weight)}%${positions[i + 1] ? `, ${labels[i + 1]} ${toPercent(positions[i + 1].weight)}%` : ''}`}
                style={{ ...style(sources.nodes[i].at + sources.nodes[i].size + gap / 2, bar.at - 5), [tall ? 'width' : 'height']: bar.size + 10 }}
                onPointerDown={beginDrag} onPointerMove={(e) => moveDrag(e, i)} onPointerUp={endDrag} onPointerCancel={endDrag} onKeyDown={(e) => nudge(e, i)} />
            ))}
            {selected !== null && positions[selected] && (
              <div className="card-place" style={tall ? undefined : { left: Math.min(Math.max(sourceLabels[selected].at - 170, 0), Math.max(width - 340, 0)), top: bar.at + bar.size + 12 }}>{children}</div>
            )}
          </>
        )}
      </div>
      <p className="trace" aria-live="polite">
        {trace()}
        {comparedWith && !active && ` Small figures: difference from ${comparedWith}, in points.`}
      </p>
    </section>
  )
}

const rect = (tall: boolean, along: number, across: number, size: number, thickness: number) =>
  tall ? { x: across, y: along, width: thickness, height: size } : { x: along, y: across, width: size, height: thickness }
