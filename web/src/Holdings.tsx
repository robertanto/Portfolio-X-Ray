import { useEffect, useState } from 'react'
import { getHoldings, type Holding, type Position } from './api'
import { display, percent } from './format'
import { PHONE } from './touch'

const PAGE = PHONE ? 20 : 50

export function Holdings({ positions }: { positions: Position[] }) {
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState<{ count: number; rows: Holding[] } | null>(null)
  const [error, setError] = useState('')

  useEffect(() => setOffset(0), [search, positions])
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => {
      getHoldings({ positions, search, offset, limit: PAGE }, controller.signal)
        .then((d) => { setData(d); setError('') })
        .catch((e) => { if (!controller.signal.aborted) setError(e.message) })
    }, 250)
    return () => { clearTimeout(timer); controller.abort() }
  }, [positions, search, offset])

  return (
    <section>
      <div className="table-head">
        <label className="field">
          <span>Search holdings</span>
          <input id="holdings-search" type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Company, ticker, fund, country…" />
        </label>
        <p className="note" aria-live="polite">{data && `${data.count.toLocaleString('en')} holdings`}</p>
      </div>
      {error && <p className="alert" role="alert">{error}</p>}
      {data && data.count === 0 && <p className="empty">{search ? `Nothing matches “${search}”.` : 'No holdings yet.'}</p>}
      {data && data.count > 0 && (
        <>
          <div className="scroll">
            <table className="holdings">
              <thead>
                <tr><th>Name</th><th>Weight</th><th>Fund</th><th>Type</th><th>Sector</th><th>Country</th><th>Currency</th></tr>
              </thead>
              <tbody>
                {data.rows.map((h, i) => (
                  <tr key={offset + i}>
                    <td>{h.name}</td><td>{percent(h.weight, 3)}</td><td>{h.fund}</td><td>{display(h.asset_class)}</td>
                    {[h.sector && display(h.sector), h.country, h.currency].map((v, c) => <td key={c} className={v ? undefined : 'none'}>{v || '–'}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="pager">
            <button disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Previous</button>
            <span>{offset + 1}–{Math.min(offset + PAGE, data.count)}</span>
            <button disabled={offset + PAGE >= data.count} onClick={() => setOffset(offset + PAGE)}>Next</button>
          </div>
        </>
      )}
    </section>
  )
}
