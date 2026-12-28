export const percent = (value: number, digits = 1) => `${(value * 100).toFixed(digits)}%`

/** Without a trailing ".0", e.g. "12.5%" but "29%" */
export const shortPercent = (value: number) => percent(value).replace('.0%', '%')

/** Signed percentage points, e.g. "+2.4" */
export const points = (change: number) => {
  const text = (change * 100).toFixed(1)
  return text === '0.0' || text === '-0.0' ? '0.0' : `${change > 0 ? '+' : '−'}${text.replace('-', '')}`
}

export const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })

/** The API's labels come from the fund files; these are the ones worth rewording. */
export const display = (label: string) => ({ Liquidità: 'Cash', 'Liquidità e/o derivati': 'Cash and derivatives', unknown: 'Unknown' })[label] ?? label

const ACRONYMS = new Set(['ASML', 'HSBC', 'TSMC', 'LVMH', 'KLA', 'SAP', 'AMD', 'IBM', 'UBS', 'AXA', 'BNP', 'ABB', 'RTX', 'GSK', 'BHP', 'NEC', 'SMC', 'CSX', 'CME', 'ING', 'BP', 'GE', 'SE', 'AG', 'SA', 'NV', 'TJX', 'UPS'])

/** "NVIDIA CORP" -> "Nvidia": fund files shout, and carry the legal form */
export const company = (name: string) => {
  const words = name.replace(/\s+(INC|CORP|CORPORATION|PLC|LTD|LIMITED|& CO|CO)\.?(-[A-Z])?(?=\s|$)/gi, '').replace(/\s+(CLASS|CL)\s+/gi, ' ').split(' ')
  if (/[a-z]/.test(name)) return words.join(' ')
  return words.map((w) => (w.length < 2 || ACRONYMS.has(w) || /\d|&/.test(w) ? w : w[0] + w.slice(1).toLowerCase())).join(' ')
}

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
