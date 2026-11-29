<script setup lang="ts">
import Plotly from 'plotly.js-dist-min'
import { onBeforeUnmount, ref, watch } from 'vue'
import { loadDataset, SpecError, type Table } from './data'
import { formatValue, PLAIN, plotConfig, resolveColors, themedLayout, themedTrace, type ThemeName, type ValueFormat } from './theme'

const props = defineProps<{ file: string; theme: ThemeName }>()
const el = ref<HTMLDivElement>()
const error = ref('')
const loading = ref(false)
const ready = ref('') // name of the graph currently rendered (used by tests/screenshots)
const info = ref<Info | null>(null)
let token = 0
let lastFile = ''
const metaCache = new Map<string, Promise<Record<string, any>>>()

interface Info { sources: string[]; period: string; retrieved: string; datasets: string; synthetic: boolean }
/** Per-dataset metadata: /data/<name>.json (optional; missing file -> {}). */
const loadMeta = (name: string): Promise<Record<string, any>> => {
  let p = metaCache.get(name)
  if (!p) {
    p = fetch(`data/${encodeURIComponent(name)}.json`).then((r) => (r.ok ? r.json() : {})).catch(() => ({}))
    metaCache.set(name, p)
  }
  return p
}

type Trace = Record<string, any>
interface Meta {
  dataset: string
  columns: Record<string, string>
  group: { column: string; value: string } | null
  aggregate?: 'sum' | 'mean' | null
}

function validate(spec: any): void {
  if (!spec || typeof spec !== 'object') throw new SpecError('Spec is not a JSON object')
  if (!Array.isArray(spec.data) || !spec.data.length) throw new SpecError("Spec has no 'data' traces")
  const L = spec.layout ?? {}
  const need: [string, any][] = [['title', L.title?.text], ['x axis title', L.xaxis?.title?.text], ['y axis title', L.yaxis?.title?.text]]
  if (spec.data.some((t: Trace) => t.yaxis === 'y2')) need.push(['y2 axis title', L.yaxis2?.title?.text])
  const missing = need.filter(([, v]) => typeof v !== 'string' || !v.trim()).map(([k]) => k)
  if (missing.length) throw new SpecError(`Spec is missing required text: ${missing.join(', ')}. Every graph needs a title and named axes.`)
  spec.data.forEach((t: Trace, i: number) => {
    const m = t.meta
    const label = `trace ${i}${t.name ? ` ('${t.name}')` : ''}`
    if (!m || typeof m.dataset !== 'string') throw new SpecError(`${label}: missing meta.dataset`)
    if (!m.columns || typeof m.columns !== 'object' || !m.columns.x) throw new SpecError(`${label}: missing meta.columns.x`)
    const need = t.type === 'candlestick' ? ['open', 'high', 'low', 'close'] : ['y']
    for (const k of need) if (!m.columns[k]) throw new SpecError(`${label}: meta.columns.${k} is required for type '${t.type}'`)
  })
}

function col(table: Table, meta: Meta, role: string, label: string) {
  const name = meta.columns[role]
  const c = table.columns[name]
  if (!c) throw new SpecError(`${label}: column '${name}' (${role}) not found in dataset '${meta.dataset}'; available: ${Object.keys(table.columns).join(', ')}`)
  return c
}

function fill(trace: Trace, table: Table): Trace {
  const meta = trace.meta as Meta
  const label = `Trace '${trace.name ?? '?'}'`
  const roles = Object.keys(meta.columns)
  const cols = Object.fromEntries(roles.map((r) => [r, col(table, meta, r, label)]))
  let idx = Array.from({ length: table.rows }, (_, i) => i)
  if (meta.group) {
    const g = table.columns[meta.group.column]
    if (!g) throw new SpecError(`${label}: group column '${meta.group.column}' not found in dataset '${meta.dataset}'; available: ${Object.keys(table.columns).join(', ')}`)
    idx = idx.filter((i) => String(g.values[i]) === meta.group!.value)
  }
  const out: Trace = { ...trace }
  if (meta.aggregate) {
    const sums = new Map<string | number | null, { s: number; n: number }>()
    for (const i of idx) {
      const k = cols.x.values[i]
      const v = cols.y.values[i]
      if (typeof v !== 'number') continue
      const a = sums.get(k) ?? { s: 0, n: 0 }
      a.s += v
      a.n += 1
      sums.set(k, a)
    }
    out.x = [...sums.keys()]
    out.y = [...sums.values()].map((a) => (meta.aggregate === 'mean' ? a.s / a.n : a.s))
    return out
  }
  for (const r of roles) out[r] = idx.map((i) => cols[r].values[i])
  return out
}

const DAY = 86400000
const isoToMs = (d: string) => Date.parse(d + 'T00:00:00Z')
const msToIso = (m: number) => new Date(m).toISOString().slice(0, 10)

/** Weekend + holiday gaps for business-day data. Returns [] when the data has weekend points (e.g. 24/7 series). */
function businessGaps(traces: Trace[]): Trace[] {
  const days = new Set<string>()
  for (const t of traces) for (const x of t.x ?? []) if (typeof x === 'string') days.add(x)
  const ms = [...days].map(isoToMs).sort((a, b) => a - b)
  if (ms.length < 5) return []
  if (ms.some((m) => [0, 6].includes(new Date(m).getUTCDay()))) return []
  const gaps = ms.slice(1).map((m, i) => (m - ms[i]) / DAY).sort((a, b) => a - b)
  if (gaps[Math.floor(gaps.length / 2)] > 4) return [] // weekly/monthly data: nothing to hide
  const holidays: string[] = []
  for (let m = ms[0]; m <= ms[ms.length - 1]; m += DAY) {
    const wd = new Date(m).getUTCDay()
    if (wd >= 1 && wd <= 5 && !days.has(msToIso(m))) holidays.push(msToIso(m))
  }
  return [{ bounds: ['sat', 'mon'] }, ...(holidays.length ? [{ values: holidays, dvalue: DAY }] : [])]
}

async function buildInfo(names: string[], tables: Map<string, Table>): Promise<Info> {
  const metas = await Promise.all(names.map(loadMeta))
  const cat: Record<string, any> = Object.fromEntries(names.map((n, i) => [n, metas[i]]))
  let lo = '', hi = ''
  for (const n of names) {
    const dc = Object.values(tables.get(n)!.columns).find((c) => c.kind === 'date')
    const vals = (dc?.values ?? []).filter((v): v is string => typeof v === 'string')
    if (!vals.length) continue
    const a = vals.reduce((m, v) => (v < m ? v : m)), b = vals.reduce((m, v) => (v > m ? v : m))
    if (!lo || a < lo) lo = a
    if (!hi || b > hi) hi = b
  }
  const fetched = names.map((n) => cat[n]?.fetched_at).filter(Boolean).sort()
  return {
    sources: [...new Set(names.map((n) => cat[n]?.source ?? 'Unknown source'))],
    period: lo ? `${lo} → ${hi}` : '—',
    retrieved: fetched.length ? fetched[fetched.length - 1] : '—',
    datasets: names.map((n) => `${n} (${tables.get(n)!.rows} rows)`).join(', '),
    synthetic: names.some((n) => cat[n]?.synthetic),
  }
}

const fmtOf = (t: Trace): ValueFormat => ({ ...PLAIN, ...(t.meta?.format ?? {}) })

/**
 * Dual axis: choose both y ranges so the first point of each axis' first series sits at the same
 * height, whatever the scales. Computed on the whole series, never on the slider window, so the
 * axes do not move (or get squeezed) when the slider does. Null unless two axes are in use.
 */
function alignRanges(traces: Trace[]): { y?: [number, number]; y2?: [number, number] } | null {
  const stat = (axis: string) => {
    const ts = traces.filter((t) => t.type === 'scatter' && t.visible !== 'legendonly' && (t.yaxis ?? 'y') === axis)
    let start: number | null = null
    let min = Infinity, max = -Infinity
    ts.forEach((t, k) => {
      ;(t.y ?? []).forEach((v: unknown, i: number) => {
        if (typeof v !== 'number') return
        if (k === 0 && start === null) start = v
        min = Math.min(min, v)
        max = Math.max(max, v)
      })
    })
    return start === null ? null : { start: start as number, min, max }
  }
  const a = stat('y'), b = stat('y2')
  if (!a || !b) return null
  const need = (s: { start: number; min: number; max: number }, f: number) => {
    const span = Math.max(s.max - s.min, 1e-12)
    return Math.max((s.start - s.min) / f, (s.max - s.start) / (1 - f), span) * 1.08
  }
  let best = 0.5, cost = Infinity
  for (let f = 0.05; f <= 0.951; f += 0.01) {
    const c = need(a, f) / Math.max(a.max - a.min, 1e-12) + need(b, f) / Math.max(b.max - b.min, 1e-12)
    if (c < cost) { cost = c; best = f }
  }
  const mk = (s: { start: number; min: number; max: number }): [number, number] => {
    const r = need(s, best)
    return [s.start - best * r, s.start + (1 - best) * r]
  }
  return { y: mk(a), y2: mk(b) }
}

/** Epoch ms of an x value: 'YYYY-MM-DD' (data) or 'YYYY-MM-DD HH:MM:SS.fff' (slider range). */
function toMs(r: unknown): number {
  const str = String(r)
  return Date.parse(str.length <= 10 ? `${str}T00:00:00Z` : `${str.replace(' ', 'T')}Z`)
}

/**
 * Single axis: y range that fits the data inside the slider window (6% padding), so narrowing the
 * window never leaves the data squeezed into a band. Areas keep the zero baseline in view, stacked
 * areas fit the cumulative total. Null (-> automatic) for bars or when nothing is visible.
 */
function fitRange(traces: Trace[], range: [string, string] | null): [number, number] | null {
  const lo = range ? toMs(range[0]) : -Infinity
  const hi = range ? toMs(range[1]) : Infinity
  const vis = traces.filter((t) => t.visible !== 'legendonly' && (t.type === 'scatter' || t.type === 'candlestick'))
  if (!vis.length || traces.some((t) => t.type === 'bar')) return null
  let min = Infinity, max = -Infinity
  const stack = new Map<string, number>()
  for (const t of vis) {
    const xs: string[] = t.x ?? []
    for (let i = 0; i < xs.length; i++) {
      const ms = toMs(xs[i])
      if (ms < lo || ms > hi) continue
      const vals = t.type === 'candlestick' ? [t.low?.[i], t.high?.[i]] : [t.y?.[i]]
      for (const v of vals) {
        if (typeof v !== 'number') continue
        if (t.stackgroup !== undefined) {
          const tot = (stack.get(xs[i]) ?? 0) + v
          stack.set(xs[i], tot)
          min = Math.min(min, 0, tot)
          max = Math.max(max, tot)
        } else {
          min = Math.min(min, t.fill === 'tozeroy' ? Math.min(0, v) : v)
          max = Math.max(max, t.fill === 'tozeroy' ? Math.max(0, v) : v)
        }
      }
    }
  }
  if (!Number.isFinite(min) || !Number.isFinite(max)) return null
  const pad = (max - min || Math.abs(max) || 1) * 0.06
  const floorZero = min >= 0 && vis.some((t) => t.fill === 'tozeroy' || t.stackgroup !== undefined)
  return [floorZero ? 0 : min - pad, max + pad]
}

/** y ranges for the current data: aligned from the full series on dual axes, fitted to the window otherwise. */
function yRanges(traces: Trace[], range: [string, string] | null): { y?: [number, number]; y2?: [number, number] } | null {
  if (traces.some((t) => t.yaxis === 'y2')) return alignRanges(traces)
  const y = fitRange(traces, range)
  return y ? { y } : null
}

/** Re-fit y after the slider moves or a series is hidden/shown. */
function refit(gd: any) {
  const xr = gd._fullLayout?.xaxis?.range
  const r = yRanges(gd.data, xr ? [xr[0], xr[1]] : null)
  const dual = gd.data.some((t: Trace) => t.yaxis === 'y2')
  Plotly.relayout(gd, (r
    ? { 'yaxis.range': r.y, 'yaxis.autorange': false, ...(dual ? { 'yaxis2.range': r.y2, 'yaxis2.autorange': false } : {}) }
    : { 'yaxis.autorange': true, ...(dual ? { 'yaxis2.autorange': true } : {}) }) as any).then(() => fullHeightSlider(gd))
}

/**
 * Plotly draws the slider's highlighted window as the visible x *and y* extent of the overview. Since the
 * main y-axis is fitted to the window, that box would be a short strip; keep it the full slider height.
 */
function fullHeightSlider(gd: HTMLElement) {
  const h = gd.querySelector('.rangeslider-bg')?.getAttribute('height')
  if (!h) return
  gd.querySelectorAll('.rangeslider-slidebox, .rangeslider-maskmin, .rangeslider-maskmax').forEach((e) => {
    e.setAttribute('height', h)
    e.setAttribute('y', '0')
  })
}

function onRelayout(ev: Record<string, unknown>) {
  const gd = el.value as any
  if (!gd || gd.data?.some((t: Trace) => t.yaxis === 'y2')) return // dual axis: fixed, see alignRanges
  if (Object.keys(ev).some((k) => k === 'xaxis.range' || k === 'xaxis.range[0]' || k === 'xaxis.range[1]' || k === 'xaxis.autorange')) refit(gd)
}

async function render() {
  const my = ++token
  error.value = ''
  loading.value = true
  try {
    const r = await fetch(`graphs/${encodeURIComponent(props.file)}`)
    if (!r.ok) throw new SpecError(`Spec '${props.file}' not found (HTTP ${r.status})`)
    let spec: any
    try {
      spec = await r.json()
    } catch {
      throw new SpecError(`Spec '${props.file}' is not valid JSON`)
    }
    validate(spec)
    const names = [...new Set<string>(spec.data.map((t: Trace) => t.meta.dataset))]
    const tables = new Map(await Promise.all(names.map(async (n) => [n, await loadDataset(n)] as const)))
    const filled: Trace[] = spec.data.map((t: Trace) => fill(t, tables.get(t.meta.dataset)!))
    filled.forEach((t) => {
      const has = (k: string) => (t[k] ?? []).some((v: unknown) => v !== null && v !== undefined && v !== '')
      const cols = t.type === 'candlestick' ? ['x', 'open', 'high', 'low', 'close'] : ['x', 'y']
      if (!cols.every(has)) {
        const m = t.meta as Meta
        throw new SpecError(`Trace '${t.name ?? '?'}' has nothing to plot: no rows with values in ${Object.values(m.columns).join(', ')}` +
          `${m.group ? ` where ${m.group.column} = '${m.group.value}'` : ''} in dataset '${m.dataset}'.`)
      }
    })
    // keep the user's hidden series across theme re-renders (but not across graphs)
    const sameGraph = lastFile === props.file
    const hidden = new Set<string>(sameGraph && el.value ? ((el.value as any).data ?? []).filter((t: Trace) => t.visible === 'legendonly').map((t: Trace) => t.name) : [])
    lastFile = props.file
    // keep the slider window across re-renders (theme switch) but not across graphs
    const xa = sameGraph && el.value ? (el.value as any)._fullLayout?.xaxis : null
    const range: [string, string] | null = spec.layout?.xaxis?.type === 'date' && xa && xa.autorange === false && xa.range ? [xa.range[0], xa.range[1]] : null
    const colors = resolveColors(filled, props.theme)
    const data = filled.map((t, i) => {
      let hover: string[] | undefined
      if (t.type !== 'candlestick') {
        const f = fmtOf(t)
        hover = (t.y ?? []).map((v: unknown) => formatValue(v, f))
      }
      const out = themedTrace(t, props.theme, colors[i], fmtOf(t), hover)
      if (hidden.has(t.name)) out.visible = 'legendonly'
      return out
    })
    info.value = await buildInfo(names, tables)
    const layout = themedLayout(spec.layout ?? {}, props.theme, spec.data, {
      rangebreaks: spec.layout?.xaxis?.type === 'date' ? businessGaps(filled) : [], colors,
      formats: {
        y: fmtOf(filled.find((t) => (t.yaxis ?? 'y') === 'y') ?? filled[0]),
        y2: fmtOf(filled.find((t) => t.yaxis === 'y2') ?? { meta: {} }),
      },
      align: yRanges(data, range), range,
      overview: data.some((t: Trace) => t.yaxis === 'y2') ? null : fitRange(data, null),
    })
    if (my !== token || !el.value) return // superseded by a newer selection
    await Plotly.react(el.value, data, layout, { ...plotConfig, toImageButtonOptions: { ...plotConfig.toImageButtonOptions, filename: spec.name } })
    const gd = el.value as any
    gd.removeAllListeners?.('plotly_relayout')
    gd.on('plotly_relayout', onRelayout)
    gd.removeAllListeners?.('plotly_restyle')
    gd.on('plotly_restyle', () => refit(gd))
    fullHeightSlider(gd)
    ready.value = spec.name
  } catch (e) {
    if (my !== token) return
    ready.value = ''
    if (el.value) Plotly.purge(el.value)
    error.value = e instanceof SpecError ? e.message : `Failed to render: ${(e as Error).message}`
  } finally {
    if (my === token) loading.value = false
  }
}

watch(
  () => [props.file, props.theme] as const,
  () => render(),
  { immediate: true, flush: 'post' },
)
onBeforeUnmount(() => el.value && Plotly.purge(el.value))
</script>

<template>
  <section :data-ready="ready" data-testid="graph-view">
    <div v-if="info && !error" class="bar" data-testid="info-card">
      <p class="meta" :title="info.datasets">
        <span>{{ info.sources.join(' · ') }}</span>
        <span>{{ info.period }}</span>
        <span>Retrieved {{ info.retrieved }}</span>
        <span v-if="info.synthetic" class="badge">synthetic</span>
      </p>
    </div>
    <p v-if="error" class="error" data-testid="graph-error">{{ error }}</p>
    <p v-else-if="loading" class="hint">Loading…</p>
    <div class="plot-card" :class="{ hidden: !!error }"><div ref="el" class="plot" /></div>
    <p v-if="!error" class="foot">Click a legend entry to hide a series · double-click to show only that one</p>
  </section>
</template>

<style scoped>
.bar { margin: 14px 4px 0; display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; }
.meta { margin: 0; display: flex; flex-wrap: wrap; gap: 4px 0; font-size: 13px; color: var(--muted); }
.meta span + span::before { content: '·'; margin: 0 10px; opacity: 0.6; }
.meta .badge::before { content: none; margin: 0; }
.meta .badge { margin-left: 10px; font-size: 11px; padding: 1px 8px; border-radius: 999px; border: 1px solid var(--muted); }
.plot-card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 20px 24px 16px; margin-top: 12px; }
.plot { width: 100%; height: 620px; }
.plot-card.hidden { display: none; }
.foot { margin: 8px 4px 0; font-size: 12px; color: var(--muted); text-align: right; }
.hint { color: var(--muted); }
.error { margin-top: 16px; background: var(--err-bg); border: 1px solid var(--err-border); color: var(--err-text); padding: 12px 16px; border-radius: 10px; white-space: pre-wrap; }
</style>

<style>
/* Softer range slider: Plotly draws the handles itself, so restyle them here. */
.plot .rangeslider-maskmin, .plot .rangeslider-maskmax { fill: var(--slider-mask) !important; }
.plot .rangeslider-slidebox { fill: var(--slider-box) !important; }
.plot .rangeslider-handle-min, .plot .rangeslider-handle-max { fill: var(--slider-handle) !important; stroke: none !important; rx: 3px; ry: 3px; }
.plot .rangeslider-rangeplot { opacity: 0.85; }
</style>
