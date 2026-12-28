export type Position = {
  weight: number
  url?: string
  name?: string
  asset_class?: string
  currency?: string
}

export type Entry = {
  label: string
  weight: number
  /** The same weight in the portfolio being compared with, if any */
  reference: number | null
  /** How much of the weight each position contributes */
  funds: Record<string, number>
}

export type BreakdownName =
  | 'asset_class' | 'country' | 'currency'
  | 'equity_sector' | 'equity_country' | 'stock'
  | 'bond_type' | 'bond_country' | 'bond_maturity'

export type Analysis = {
  issues: string[]
  labels: string[]
  sources: { fund: string; downloaded: string | null }[]
  total: number
  equity: number
  bond: number
  active_share: number | null
  breakdowns: Record<BreakdownName, Entry[]>
  overlap: { funds: string[]; matrix: number[][] }
  holdings_count: number
}

export type Start = {
  file: string
  positions: Position[]
  scenarios: string[]
  benchmarks: Record<string, Position[]>
}

export type Holding = {
  name: string
  ticker: string
  fund: string
  asset_class: string
  sector: string | null
  country: string | null
  currency: string | null
  weight: number
}

async function call<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/${path}`, {
      signal,
      ...(body !== undefined && {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('Can’t reach the Portfolio X-Ray server. Check that “python api.py” is running.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `The server returned an error (${response.status}).`)
  }
  return data
}

export const getStart = () => call<Start>('start')
export const analyze = (
  request: { positions: Position[]; reference: Position[] | null; refresh?: boolean },
  signal?: AbortSignal,
) => call<Analysis>('analyze', request, signal)
export const getHoldings = (
  request: { positions: Position[]; search: string; offset: number; limit: number },
  signal?: AbortSignal,
) => call<{ count: number; rows: Holding[] }>('holdings', request, signal)
export const getScenario = (name: string) => call<Position[]>(`scenarios/${encodeURIComponent(name)}`)
export const saveScenario = (name: string, positions: Position[]) =>
  call<{ name: string; scenarios: string[] }>('scenarios', { name, positions })
