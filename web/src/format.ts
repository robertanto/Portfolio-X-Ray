export const percent = (value: number, digits = 1) => `${(value * 100).toFixed(digits)}%`

/** Signed percentage points, e.g. "+2.4" */
export const points = (change: number) => {
  const text = (change * 100).toFixed(1)
  return text === '0.0' || text === '-0.0' ? '0.0' : `${change > 0 ? '+' : '−'}${text.replace('-', '')}`
}

/** The API's labels come from the fund files; this one is still Italian there. */
export const display = (label: string) => (label === 'Liquidità' ? 'Cash' : label)

/** Without a trailing ".0", e.g. "12.5%" but "29%" */
export const shortPercent = (value: number) => percent(value).replace('.0%', '%')

export const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })

/** Colour slot of each position name */
export type Colors = Record<string, number>

/** Positions keep their colour when others come and go; new ones take the first free slot. */
export function assignColors(old: Colors, names: string[]): Colors {
  const colors: Colors = {}
  for (const name of names) if (name in old) colors[name] = old[name]
  for (const name of names) {
    if (name in colors) continue
    const used = Object.values(colors)
    let slot = 1
    while (used.includes(slot)) slot++
    colors[name] = slot
  }
  return colors
}

/** Past eight there is no distinct hue left. */
export const positionColor = (colors: Colors, name: string) =>
  colors[name] <= 8 ? `var(--series-${colors[name]})` : 'var(--series-rest)'
