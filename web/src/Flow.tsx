import { useEffect, useMemo, useRef, useState } from 'react'
import type { Analysis, BreakdownName, Entry } from './api'
import { display, positionColor, shortPercent, type Colors } from './format'

const VIEWS: { name: BreakdownName; label: string }[] = [
  { name: 'country', label: 'Countries' },
  { name: 'currency', label: 'Currencies' },
  { name: 'asset_class', label: 'Asset classes' },
  { name: 'equity_sector', label: 'Equity sectors' },
]
const MAX_TARGETS = 9
const REST = 'Everything else'
const NONE = 'No country'
const GAP = 9
const NODE = 10

type Link = { source: number; target: number; weight: number }

/** Links from each position to the largest exposures, with the tail folded into one. */
function buildLinks(analysis: Analysis, view: BreakdownName) {
  const { labels, breakdowns } = analysis
  const entries: Entry[] = breakdowns[view]
  const shown = entries.length > MAX_TARGETS ? entries.slice(0, MAX_TARGETS - 1) : entries
  const targets = shown.map((e) => e.label)
  const names = [...new Set(labels)]
  const weights = new Map<string, number>()
  const add = (source: number, target: string, weight: number) => {
    if (source < 0 || weight <= 0) return
    if (!targets.includes(target)) targets.push(target)
    const key = `${source}|${targets.indexOf(target)}`
    weights.set(key, (weights.get(key) ?? 0) + weight)
  }
  entries.forEach((e, i) => {
    for (const [fund, w] of Object.entries(e.funds)) add(names.indexOf(fund), i < shown.length ? e.label : REST, w)
  })
  if (view === 'country') {
    // Gold and crypto have no country; show them rather than let them vanish
    names.forEach((fund, i) => {
      const total = breakdowns.asset_class.reduce((sum, e) => sum + (e.funds[fund] ?? 0), 0)
      const placed = entries.reduce((sum, e) => sum + (e.funds[fund] ?? 0), 0)
      if (total - placed > 0.0005) add(i, NONE, total - placed)
    })
  }
  const links: Link[] = [...weights].map(([key, weight]) => {
    const [source, target] = key.split('|').map(Number)
    return { source, target, weight }
  })
  return { names, targets, links }
}

export function Flow({ analysis, colors }: { analysis: Analysis; colors: Colors }) {
  const [view, setView] = useState<BreakdownName>('country')
  const [active, setActive] = useState<{ side: 'source' | 'target'; index: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])

  const { names, targets, links } = useMemo(() => buildLinks(analysis, view), [analysis, view])
  const narrow = width < 620
  const margin = narrow ? Math.min(118, width * 0.31) : 205
  const height = narrow ? 500 : 400

  const layout = useMemo(() => {
    const sum = (side: 'source' | 'target', i: number) =>
      links.reduce((total, l) => (l[side] === i ? total + l.weight : total), 0)
    const sources = names.map((_, i) => sum('source', i))
    const ends = targets.map((_, i) => sum('target', i))
    const total = sources.reduce((a, b) => a + b, 0)
    const count = Math.max(sources.filter((w) => w > 0).length, ends.filter((w) => w > 0).length)
    const scale = total > 0 ? (height - GAP * (count - 1) - 20) / total : 0
    const stack = (values: number[]) => {
      const used = values.filter((w) => w > 0).length
      let y = (height - total * scale - GAP * (used - 1)) / 2
      return values.map((w) => {
        const top = y
        if (w > 0) y += w * scale + GAP
        return { top, size: w * scale, weight: w }
      })
    }
    return { sources: stack(sources), targets: stack(ends), scale }
  }, [links, names, targets, height])

  const paths = useMemo(() => {
    const left = margin + NODE
    const right = width - margin - NODE
    const mid = (left + right) / 2
    const out = layout.sources.map((n) => n.top)
    const into = layout.targets.map((n) => n.top)
    return [...links]
      .sort((a, b) => a.source - b.source || a.target - b.target)
      .map((l) => {
        const size = l.weight * layout.scale
        const y0 = out[l.source]
        const y1 = into[l.target]
        out[l.source] += size
        into[l.target] += size
        return {
          ...l,
          d: `M${left},${y0}C${mid},${y0} ${mid},${y1} ${right},${y1}V${y1 + size}C${mid},${y1 + size} ${mid},${y0 + size} ${left},${y0 + size}Z`,
        }
      })
  }, [links, layout, margin, width])

  const lit = (l: Link) => !active || l[active.side] === active.index
  const activeText = () => {
    if (!active) return null
    const isSource = active.side === 'source'
    const own = links.filter((l) => l[active.side] === active.index).sort((a, b) => b.weight - a.weight)
    const parts = own.slice(0, 3).map((l) => `${shortPercent(l.weight)} ${isSource ? 'to' : 'from'} ${display(isSource ? targets[l.target] : names[l.source])}`)
    return `${display(isSource ? names[active.index] : targets[active.index])}: ${parts.join(', ')}${own.length > 3 ? ' and more' : ''}`
  }

  const labels = (side: 'source' | 'target') => {
    const nodes = side === 'source' ? layout.sources : layout.targets
    // Small neighbours would print over each other, so push labels apart
    let last = -Infinity
    return nodes.map((node, i) => {
      if (node.weight <= 0) return null
      const text = display(side === 'source' ? names[i] : targets[i])
      // On a phone there's no room for the issuer, which many funds share anyway
      const short = narrow && side === 'source' ? text.replace(/^(iShares|Amundi|Xtrackers|Vanguard) (Core )?/, '') : text
      const lines = (narrow ? 1 : 0) + (short.length > (narrow ? 15 : 22) ? 2 : 1)
      const y = Math.max(node.top + node.size / 2, last + 2 + lines * 14)
      last = y
      return (
        <button
          key={text}
          className={`flow-label ${side}`}
          style={{ top: y, width: margin - 8 }}
          data-dim={active !== null && !(active.side === side && active.index === i) && !links.some((l) => l[side] === i && lit(l))}
          onPointerEnter={() => setActive({ side, index: i })}
          onPointerLeave={() => setActive(null)}
          onFocus={() => setActive({ side, index: i })}
          onBlur={() => setActive(null)}
          title={text}
        >
          <span>{short}</span> <b>{shortPercent(node.weight)}</b>
        </button>
      )
    })
  }

  return (
    <section className="flow" aria-label="Look-through">
      <div className="flow-head">
        <h2>What’s inside your funds</h2>
        <div className="switch" role="group" aria-label="Show">
          {VIEWS.map((v) => (
            <button key={v.name} aria-pressed={view === v.name} onClick={() => setView(v.name)}>
              {v.label}
            </button>
          ))}
        </div>
      </div>
      <div className="flow-plot" ref={box} style={{ height }}>
        {width > 0 && links.length > 0 && (
          <>
            <svg width={width} height={height} aria-hidden="true">
              {paths.map((p) => (
                <path key={`${p.source}-${p.target}`} d={p.d} fill={positionColor(colors, names[p.source])} fillOpacity={lit(p) ? (active ? 0.8 : 0.5) : 0.08} />
              ))}
              {layout.sources.map((n, i) => n.weight > 0 && (
                <rect key={names[i]} x={margin} y={n.top} width={NODE - 2} height={Math.max(n.size, 1)} rx={2} fill={positionColor(colors, names[i])} />
              ))}
              {layout.targets.map((n, i) => n.weight > 0 && (
                <rect key={targets[i]} x={width - margin - NODE + 2} y={n.top} width={NODE - 2} height={Math.max(n.size, 1)} rx={2} className="flow-end" />
              ))}
            </svg>
            {labels('source')}
            {labels('target')}
          </>
        )}
        {links.length === 0 && <p className="empty">{view === 'equity_sector' ? 'There are no equities in this portfolio.' : 'Add a position with a weight to see what’s inside.'}</p>}
      </div>
      <p className="flow-note" aria-live="polite">
        {activeText() ?? (view === 'equity_sector' ? 'Shares of your equities only. Point at a name to trace it.' : 'Shares of your whole portfolio. Point at a name to trace it.')}
      </p>
    </section>
  )
}
