import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Asset, Market, Position } from './api.ts'
import { fundamentals, keyOf } from './numbers.ts'

const near = (a: number | null, b: number, within = 1e-9) => assert.ok(a !== null && Math.abs(a - b) < within, `${a} is not ${b}`)

const asset = (values: Partial<Asset>): Asset => ({
  kind: 'equity', ter: null, pe: null, pb: null, yield: null, duration: null, coupon: null, as_of: null, maturity: null,
  distributing: false, since: null, stand_in: null, valued_like: null, returns: Array(48).fill(0.01), ...values,
})
const months = Array.from({ length: 48 }, (_, i) => `${2023 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, '0')}`)
const updown = months.map((_, i) => (i % 2 ? -0.01 : 0.03))
const downup = months.map((_, i) => (i % 2 ? 0.03 : -0.01))

const market: Market = {
  months, cash: Array(48).fill(0.002), cash_rate: 0.027, euro_yield: 0.036, world: 'http/world', issues: [],
  assets: {
    'http/world': asset({ pe: 25, pb: 4, ter: 0.002, returns: updown }),
    'http/cheap': asset({ pe: 10, pb: 1, ter: 0.004, returns: downup }),
    'http/silent': asset({ valued_like: 'http/world', returns: updown }),
    'http/bonds': asset({ kind: 'bond', yield: 0.04, duration: 6, ter: 0.001 }),
    'http/bonds2': asset({ kind: 'bond', ter: 0.001 }),
    'http/young': asset({ pe: 20, returns: [...Array(30).fill(null), ...Array(18).fill(0.02)] }),
    'http/late': asset({ returns: [...Array(10).fill(null), ...updown.slice(10, 47), null] }),
    'Gold|Commodity|': asset({ kind: 'gold' }),
    'Cash|Liquidità|EUR': asset({ kind: 'cash', returns: Array(48).fill(0.002) }),
  },
}
const hold = (weights: Record<string, number>): Position[] => Object.entries(weights).map(([url, weight]) => ({ url, weight }))

test('keys match the server', () => {
  assert.equal(keyOf({ weight: 1, url: 'http/a', currency: 'EUR' }), 'http/a')
  assert.equal(keyOf({ weight: 1, name: 'Gold', asset_class: 'Commodity' }), 'Gold|Commodity|')
})

test('P/E combines profits, not ratios', () => {
  const f = fundamentals(hold({ 'http/world': 0.4, 'http/cheap': 0.4, 'http/bonds': 0.2 }), market)
  near(f.pe, 1 / ((1 / 25 + 1 / 10) / 2)) // 14.3, not 17.5
  near(f.yield, 0.04)
  near(f.ter, 0.4 * 0.002 + 0.4 * 0.004 + 0.2 * 0.001)
  assert.equal(f.atLeast, false)
  assert.equal(fundamentals(hold({ 'http/world': 1, 'http/silent': 1 }), market).atLeast, true)
})

test('unpublished facts are borrowed or left out, never counted as zero', () => {
  near(fundamentals(hold({ 'http/silent': 1 }), market).pe, 25)
  assert.equal(fundamentals(hold({ 'http/silent': 1 }), market).ter, null)
  near(fundamentals(hold({ 'http/bonds': 0.5, 'http/bonds2': 0.5 }), market).duration, 6)
  assert.equal(fundamentals(hold({ 'http/bonds': 1 }), market).pe, null)
})
