import type { Position, Start } from './api'
import { recall, remember } from './storage'

/** Stands in for the server in the demo: the same requests, answered in the browser. */

const SCENARIOS = 'demo-scenarios'
type Answer = { status: number; data: unknown }

const worker = new Worker(new URL('./demo.worker.ts', import.meta.url), { type: 'module' })
const waiting = new Map<number, { resolve: (a: Answer) => void; reject: (e: Error) => void }>()
worker.onmessage = ({ data }: MessageEvent<{ id: number; answer?: string; error?: string }>) => {
  const request = waiting.get(data.id)
  waiting.delete(data.id)
  if (data.answer) request?.resolve(JSON.parse(data.answer))
  else request?.reject(new Error(`The demo couldn’t start. It needs a recent browser and a connection to load Python. (${data.error})`))
}

let last = 0
const ask = (path: string, body?: unknown) => new Promise<Answer>((resolve, reject) => {
  waiting.set(++last, { resolve, reject })
  worker.postMessage({ id: last, bundle: new URL('demo.zip', document.baseURI).href, path, body: body === undefined ? '' : JSON.stringify(body) })
})

const saved = (): Record<string, Position[]> => {
  try { return JSON.parse(recall(SCENARIOS) ?? '{}') } catch { return {} }
}

/** One request at a time, so those given up on while waiting never run */
let line: Promise<unknown> = Promise.resolve()

export function answer(path: string, body?: unknown, signal?: AbortSignal): Promise<Answer> {
  const next = line.then(async () => {
    signal?.throwIfAborted()
    const result = await ask(path, body)
    signal?.throwIfAborted()
    if (path === 'start') {
      // Python forgets its files when the page closes; the browser remembers the scenarios
      const known = (result.data as Start).scenarios
      for (const [name, positions] of Object.entries(saved())) {
        if (!known.includes(name)) await ask('scenarios', { name, positions })
      }
      return ask('start')
    }
    if (path === 'scenarios' && result.status < 300) {
      const { name } = result.data as { name: string }
      remember(SCENARIOS, JSON.stringify({ ...saved(), [name]: (body as { positions: Position[] }).positions }))
    }
    return result
  })
  line = next.catch(() => {})
  return next
}
