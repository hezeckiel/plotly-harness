import { csvParse } from 'd3-dsv'

export class SpecError extends Error {}

export type Kind = 'date' | 'number' | 'string'
export interface Table {
  rows: number
  columns: Record<string, { kind: Kind; values: (string | number | null)[] }>
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/
const cache = new Map<string, Promise<Table>>()

/** Fetch + parse each dataset once. Dates stay ISO strings (Plotly parses them without timezone shifts). */
export function loadDataset(name: string): Promise<Table> {
  let p = cache.get(name)
  if (!p) {
    p = fetchTable(name)
    p.catch(() => cache.delete(name)) // don't cache failures
    cache.set(name, p)
  }
  return p
}

async function fetchTable(name: string): Promise<Table> {
  const r = await fetch(`/data/${encodeURIComponent(name)}.csv`)
  if (!r.ok) throw new SpecError(`Dataset '${name}' not found (GET /data/${name}.csv → ${r.status})`)
  const parsed = csvParse(await r.text())
  const columns: Table['columns'] = {}
  for (const col of parsed.columns) {
    const raw = parsed.map((row) => row[col] ?? '')
    const present = raw.filter((v) => v !== '')
    let kind: Kind = 'string'
    if (present.length && present.every((v) => ISO_DATE.test(v))) kind = 'date'
    else if (present.length && present.every((v) => Number.isFinite(Number(v)))) kind = 'number'
    columns[col] = {
      kind,
      values: raw.map((v) => (v === '' ? null : kind === 'number' ? Number(v) : v)),
    }
  }
  return { rows: parsed.length, columns }
}
