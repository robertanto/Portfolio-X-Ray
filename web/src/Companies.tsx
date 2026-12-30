import { hierarchy, treemap, treemapSquarify } from 'd3-hierarchy'
import { useEffect, useRef, useState } from 'react'
import type { Entry } from './api'
import { company, percent, positionColor, type Colors } from './format'

type Node = { entry?: Entry; children?: Node[] }

/** The name, or its first word, as large as fits without breaking a word. Otherwise its beginning, or null in the tiniest tiles. */
function fitText(name: string, width: number, height: number) {
  for (const words of [name, name.split(' ')[0]]) {
    const longest = Math.max(...words.split(' ').map((word) => word.length))
    const size = Math.min(Math.max(Math.sqrt(width * height) / 7, 13), 26, width / (longest * 0.62))
    const lines = Math.ceil((words.length * size * 0.6) / width)
    if (size >= 11.5 && lines * size * 1.1 <= height) return { words, size, height: lines * size * 1.1 }
  }
  return width >= 40 && height >= 13 ? { words: name.split(' ')[0], size: 11.5, height: 13 } : null
}

/** The largest companies by size. The strip along each tile shows which funds hold it. */
export function Companies({ entries, colors, comparedWith }: { entries: Entry[]; colors: Colors; comparedWith: string | null }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [open, setOpen] = useState<string | null>(null)
  useEffect(() => {
    const observer = new ResizeObserver(([e]) => setWidth(e.contentRect.width))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])

  const narrow = width < 560
  const height = narrow ? 460 : 480
  const shown = entries.filter((e) => e.weight > 0).slice(0, narrow ? 12 : 24)
  const root = treemap<Node>().tile(treemapSquarify.ratio(1.3)).size([Math.max(width, 1), height]).paddingInner(3).round(true)(
    hierarchy<Node>({ children: shown.map((entry) => ({ entry })) }).sum((n) => n.entry?.weight ?? 0),
  )
  const covered = shown.reduce((sum, e) => sum + e.weight, 0)
  const picked = shown.find((e) => e.label === open)
  const funds = picked && Object.entries(picked.funds).filter(([, w]) => w > 0).sort((a, b) => b[1] - a[1])

  return (
    <div className="companies">
      <div ref={box} className="tiles" style={{ height }}>
        {width > 0 && shown.length > 0 && root.leaves().map(({ data, x0, x1, y0, y1 }) => {
          const e = data.entry!
          const [w, h] = [x1 - x0, y1 - y0]
          const name = company(e.label)
          const text = fitText(name, w - 16, h - 22)
          return (
            <button key={e.label} style={{ left: x0, top: y0, width: w, height: h }} aria-pressed={open === e.label}
              aria-label={`${name}, ${percent(e.weight)} of your equities`} title={`${name} ${percent(e.weight, 2)}`}
              onClick={() => setOpen(open === e.label ? null : e.label)}>
              {text && <span className="name" style={{ fontSize: text.size }}>{text.words}</span>}
              {text && text.height + 42 <= h && <span className="share">{percent(e.weight)}</span>}
              <span className="strip">
                {Object.entries(e.funds).filter(([, part]) => part > 0).map(([fund, part]) => <i key={fund} style={{ flexGrow: part * 1000, background: positionColor(colors, fund) }} />)}
              </span>
            </button>
          )
        })}
      </div>
      <div className="origin" aria-live="polite">
        {picked && funds ? (
          <>
            <h4>{company(picked.label)} <b>{percent(picked.weight, 2)}</b></h4>
            {funds.map(([fund, w]) => <p key={fund}><i style={{ background: positionColor(colors, fund) }} /><span>{fund}</span><b>{percent(w, 2)}</b></p>)}
            {comparedWith && picked.reference !== null && <p className="was"><i className="tick-key" /><span>{comparedWith}</span><b>{percent(picked.reference, 2)}</b></p>}
          </>
        ) : <p>These {shown.length} companies are {percent(covered, 0)} of your equities. The coloured strip shows which funds hold them. Select one for the details.</p>}
      </div>
    </div>
  )
}
