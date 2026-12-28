import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Asset, Market, Position } from './api.ts'
import { byYear, commonWindow, correlations, DEFAULTS, estimate, expected, fundamentals, keyOf, risk } from './numbers.ts'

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
const all = { start: 0, end: 48 }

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

test('estimates by kind of asset', () => {
  const value = (key: string) => estimate(key, market, DEFAULTS)!.value
  near(value('http/world'), 0.04 + 0.02 - 0.002)
  near(value('http/cheap'), (0.1 + 0.04) / 2 + 0.02 - 0.004) // pulled halfway to the world's
  near(value('http/bonds'), 0.04 - 0.001)
  near(value('http/bonds2'), 0.036 - 0.001)
  near(value('Gold|Commodity|'), 0.02)
  near(value('Cash|Liquidità|EUR'), 0.027)
})

test('own numbers win, and the portfolio is their weighted average', () => {
  const own = { inflation: 0.03, own: { 'Gold|Commodity|': 0.05 } }
  near(estimate('Gold|Commodity|', market, own)!.value, 0.05)
  near(expected(hold({ 'Gold|Commodity|': 1, 'http/bonds': 3 }), market, own), (0.05 + 3 * 0.039) / 4)
})

test('no estimate without what it is based on', () => {
  const bare = { ...market, cash_rate: null, assets: { ...market.assets, 'http/world': asset({}) } }
  assert.equal(estimate('Cash|Liquidità|EUR', bare, DEFAULTS), null)
  assert.equal(estimate('http/cheap', bare, DEFAULTS), null)
  assert.equal(expected(hold({ 'http/cheap': 1 }), bare, DEFAULTS), null)
})

test('return, volatility, worst fall and Sharpe ratio', () => {
  const r = risk(hold({ 'http/world': 1 }), market, all)!
  near(r.yearly, (1.03 * 0.99) ** 6 - 1)
  near(r.volatility, 0.02 * Math.sqrt(48 / 47) * Math.sqrt(12))
  near(r.worst, -0.01)
  near(r.sharpe, ((0.01 - 0.002) / (0.02 * Math.sqrt(48 / 47))) * Math.sqrt(12))
  assert.ok(r.margin! > 0.9 && r.margin! < 1.1) // about 1.96 / sqrt(4 years)
  assert.equal(r.growth.length, 49)
})

test('opposites cancel out, and shares of risk add up to 1', () => {
  const r = risk(hold({ 'http/world': 0.5, 'http/cheap': 0.5 }), market, all)!
  near(r.volatility, 0)
  const s = risk(hold({ 'http/world': 0.7, 'http/cheap': 0.1, 'http/bonds': 0.2 }), market, all)!
  near(s.parts.reduce((a, p) => a + p.risk, 0), 1)
  assert.ok(s.parts[1].risk < 0) // it softened the rest
  near(correlations(['http/world', 'http/cheap'], market, all)[0][1], -1)
  assert.equal(correlations(['http/world', 'http/bonds'], market, all)[0][1], null)
})

test('weights need not add up to 1', () => {
  const [half, full] = [0.25, 0.5].map((w) => risk(hold({ 'http/world': w, 'http/bonds': w }), market, all)!)
  near(half.volatility, full.volatility)
})

test('young positions are left out and named; others shorten the window', () => {
  const mine = hold({ 'http/world': 0.4, 'http/late': 0.4, 'http/young': 0.2 })
  const window = commonWindow([mine], market)!
  assert.deepEqual(window, { start: 10, end: 47 })
  const r = risk(mine, market, window)!
  assert.deepEqual(r.missing, ['http/young'])
  near(r.parts[0].weight, 0.5)
  assert.equal(commonWindow([hold({ 'http/young': 1 })], market), null)
  assert.equal(commonWindow([[]], market), null)
})

test('years are compounded and say how many months they cover', () => {
  const years = byYear(updown.slice(10), months, { start: 10, end: 48 })
  assert.deepEqual(years.map((y) => [y.year, y.months]), [['2023', 2], ['2024', 12], ['2025', 12], ['2026', 12]])
  near(years[1].value, (1.03 * 0.99) ** 6 - 1)
})
