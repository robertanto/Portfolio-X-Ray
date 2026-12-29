/// <reference lib="webworker" />
/** Runs the app's Python code off the page's own thread, so the page never freezes. */

const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/'

type Python = {
  loadPackage(names: string[]): Promise<unknown>
  unpackArchive(data: ArrayBuffer, format: string): void
  runPython(code: string): unknown
}

let handle: Promise<(path: string, body: string) => string> | null = null

async function start(bundle: string) {
  const [{ loadPyodide }, response] = await Promise.all([
    import(/* @vite-ignore */ `${PYODIDE}pyodide.mjs`) as Promise<{ loadPyodide(options: { indexURL: string }): Promise<Python> }>,
    fetch(bundle),
  ])
  if (!response.ok) throw new Error(`The demo’s data couldn’t be loaded (${response.status}).`)
  const python = await loadPyodide({ indexURL: PYODIDE })
  await python.loadPackage(['pandas', 'pydantic', 'pyyaml', 'requests'])
  python.unpackArchive(await response.arrayBuffer(), 'zip')
  return python.runPython('import sys\nsys.path.insert(0, ".")\nimport bridge\nbridge.handle') as (path: string, body: string) => string
}

self.onmessage = async ({ data }: MessageEvent<{ id: number; bundle: string; path: string; body: string }>) => {
  try {
    handle ??= start(data.bundle)
    self.postMessage({ id: data.id, answer: (await handle)(data.path, data.body) })
  } catch (error) {
    handle = null // so "Try again" does
    self.postMessage({ id: data.id, error: error instanceof Error ? error.message : String(error) })
  }
}
