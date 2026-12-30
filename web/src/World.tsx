import { geoNaturalEarth1, geoPath } from 'd3-geo'
import type { FeatureCollection, Geometry } from 'geojson'
import { useMemo, useState, type PointerEvent } from 'react'
import { feature } from 'topojson-client'
import type { GeometryCollection, Topology } from 'topojson-specification'
import atlas from 'world-atlas/countries-110m.json'
import type { Entry } from './api'
import { company, percent } from './format'
import { TOUCH } from './touch'

/** Map names that differ from the ones in the fund data */
const NAMES: Record<string, string> = {
  'United States of America': 'United States', Czechia: 'Czech Republic', 'Dominican Rep.': 'Dominican Republic',
  'Bosnia and Herz.': 'Bosnia and Herzegovina', Macedonia: 'North Macedonia', "Côte d'Ivoire": 'Ivory Coast',
}
/** Places too small for this map's outlines */
const SMALL: Record<string, [number, number]> = {
  'Hong Kong': [114.2, 22.3], Singapore: [103.8, 1.35], Macau: [113.5, 22.2], Bermuda: [-64.8, 32.3], Bahrain: [50.5, 26], Malta: [14.4, 35.9],
  Mauritius: [57.5, -20.2], 'Cayman Islands': [-81.2, 19.3], Jersey: [-2.1, 49.2], Guernsey: [-2.6, 49.5], Liechtenstein: [9.5, 47.1], Andorra: [1.5, 42.5],
}
/**
 * One hue, faint to bright, on the film. Each step is roughly double the last: with even steps,
 * one country that outweighs the rest would leave them all black.
 */
const LIMITS = [0.0025, 0.005, 0.01, 0.02, 0.05, 0.15]
const STEPS = ['#1c485f', '#25647f', '#2f80a6', '#4a9dc6', '#7cbddc', '#b3dcf0', '#f2fbff']
const fill = (weight: number) => STEPS[LIMITS.filter((limit) => weight >= limit).length]
const WIDTH = 960
const HEIGHT = 440

const topology = atlas as unknown as Topology<{ countries: GeometryCollection<{ name: string }> }>
const world = feature(topology, topology.objects.countries) as FeatureCollection<Geometry, { name: string }>
const land = { ...world, features: world.features.filter((f) => f.properties.name !== 'Antarctica') }
const projection = geoNaturalEarth1().fitSize([WIDTH, HEIGHT], land)
const draw = geoPath(projection)
const shapes = land.features.map((f) => ({ name: NAMES[f.properties.name] ?? f.properties.name, d: draw(f) ?? '' }))

export function World({ entries, comparedWith }: { entries: Entry[]; comparedWith: string | null }) {
  const [over, setOver] = useState<string | null>(null)
  const byName = useMemo(() => new Map(entries.map((e) => [e.label, e])), [entries])
  const props = (name: string) => {
    const weight = byName.get(name)?.weight ?? 0
    return {
      className: 'land',
      'data-over': over === name,
      style: weight > 0 ? { fill: fill(weight) } : undefined,
      onPointerEnter: () => setOver(name),
      // Lifting a finger also counts as leaving
      onPointerLeave: (e: PointerEvent) => { if (e.pointerType !== 'touch') setOver(null) },
    }
  }
  const entry = over ? byName.get(over) : undefined
  const main = entry && Object.entries(entry.funds).sort((a, b) => b[1] - a[1])[0]

  return (
    <figure className="world">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label="World map of your country exposure. The list beside it has the figures."
        onPointerDown={(e) => { if (e.target === e.currentTarget) setOver(null) }}>
        {shapes.map((s) => <path key={s.name} d={s.d} {...props(s.name)} />)}
        {Object.entries(SMALL).filter(([name]) => (byName.get(name)?.weight ?? 0) > 0).map(([name, at]) => {
          const [x, y] = projection(at)!
          return <circle key={name} cx={x} cy={y} r={3.5} {...props(name)} />
        })}
      </svg>
      <figcaption>
        <p aria-live="polite">
          {over ? (
            <>
              <b>{over} {percent(entry?.weight ?? 0)}</b>
              {main && main[1] > 0 && <> mostly from {company(main[0])}</>}
              {comparedWith && <> ({comparedWith} {percent(entry?.reference ?? 0)})</>}
            </>
          ) : `${TOUCH ? 'Tap' : 'Point at'} a country for its share of your portfolio.`}
        </p>
        <span className="scale" aria-hidden="true">{STEPS.map((c, i) => <span key={c}><i style={{ background: c }} />{i === 0 ? '0' : +(LIMITS[i - 1] * 100).toFixed(2)}{i === STEPS.length - 1 ? '%+' : ''}</span>)}</span>
      </figcaption>
    </figure>
  )
}
