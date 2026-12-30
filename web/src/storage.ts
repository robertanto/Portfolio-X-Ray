/** localStorage throws when the browser blocks site data. Then things are just forgotten when the page closes. */
export const recall = (key: string): string | null => {
  try { return localStorage.getItem(key) } catch { return null }
}
export const remember = (key: string, value: string) => {
  try { localStorage.setItem(key, value) } catch { /* not remembered */ }
}
