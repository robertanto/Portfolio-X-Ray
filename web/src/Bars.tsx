import { useState } from 'react'
import type { Entry } from './api'
import { company, display, percent, points, positionColor, type Colors } from './format'

type Props = {
  title: string
  note?: string
  entries: Entry[]
  colors: Colors
  /** Name of the portfolio the ticks stand for; null hides them */
  comparedWith: string | null
  top?: number
  empty: string
  companies?: boolean
}

/** Ranked bars. A tick marks the compared portfolio; a row opens to show which funds it comes from. */
export function Bars({ title, note, entries, colors, comparedWith, top = 10, empty, companies }: Props) {
  const [all, setAll] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const rows = all ? entries : entries.slice(0, top)
  const max = Math.max(...entries.map((e) => Math.max(e.weight, comparedWith ? e.reference ?? 0 : 0)), 0.0001)
  const width = (value: number) => `${(Math.max(value, 0) / max) * 100}%`

  return (
    <section className="bars">
      {title && <h3>{title}</h3>}
      {note && <p className="note">{note}</p>}
      {entries.length === 0 && <p className="empty">{empty}</p>}
      <ul data-compare={comparedWith !== null}>
        {rows.map((e) => {
          const reference = comparedWith ? e.reference : null
          const isOpen = open === e.label
          const funds = Object.entries(e.funds).filter(([, w]) => w > 0).sort((a, b) => b[1] - a[1])
          return (
            <li key={e.label}>
              <button aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : e.label)}>
                <span className="bar-label" title={display(e.label)}>{companies ? company(e.label) : display(e.label)}</span>
                <span className="bar-track">
                  <span className="bar" style={{ width: width(e.weight) }} />
                  {reference !== null && <span className="tick" style={{ left: width(reference) }} />}
                </span>
                <span className="bar-value">{percent(e.weight)}</span>
                {reference !== null && (
                  <span className="bar-change" title={`${comparedWith}: ${percent(reference)}`}>
                    <span className="sr">Change in points: </span>{points(e.weight - reference)}
                  </span>
                )}
              </button>
              {isOpen && (
                <div className="origin">
                  {funds.length === 0 && <p>Nothing in the current portfolio{reference !== null && `; ${percent(reference)} in ${comparedWith}`}.</p>}
                  {funds.map(([fund, w]) => (
                    <p key={fund}>
                      <i style={{ background: positionColor(colors, fund) }} />
                      <span>{fund}</span>
                      <b>{percent(w, 2)}</b>
                    </p>
                  ))}
                  {reference !== null && funds.length > 0 && <p className="was"><i className="tick-key" /><span>{comparedWith}</span><b>{percent(reference, 2)}</b></p>}
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {entries.length > top && (
        <button className="more" onClick={() => setAll(!all)}>
          {all ? 'Show fewer' : `Show ${entries.length === 100 ? 'top' : 'all'} ${entries.length}`}
        </button>
      )}
    </section>
  )
}
