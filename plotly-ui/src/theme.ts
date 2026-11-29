export type ThemeName = 'dark' | 'light'
type Obj = Record<string, any>

/** Okabe-Ito based palette (colorblind-safe). Spec colours are *names*; hex values are chosen per theme for contrast. */
export const COLOR_ORDER = ['blue', 'orange', 'green', 'pink', 'yellow', 'sky', 'vermillion', 'gray'] as const
const COLORS: Record<ThemeName, Record<string, string>> = {
  dark: { blue: '#4c9be8', orange: '#f5a623', green: '#2bc4a0', pink: '#e58fc0', yellow: '#f0e442', sky: '#8fd4f7', vermillion: '#f26b3a', gray: '#9aa5b1' },
  light: { blue: '#0072b2', orange: '#d98a00', green: '#009e73', pink: '#c25a97', yellow: '#b89b00', sky: '#3aa0dc', vermillion: '#d55e00', gray: '#6b7280' },
}

const CANDLE: Record<ThemeName, { up: string; down: string }> = {
  dark: { up: '#3ecf9a', down: '#ff6b7a' },
  light: { up: '#2a9d6f', down: '#c0392b' },
}

interface Palette { card: string; text: string; tick: string; grid: string; line: string; tipBg: string; tipBorder: string }
const palettes: Record<ThemeName, Palette> = {
  dark: { card: '#161b22', text: '#e6e9ee', tick: '#e6e9ee', grid: 'rgba(255,255,255,0.08)', line: 'rgba(255,255,255,0.22)', tipBg: 'rgba(13,17,23,0.96)', tipBorder: 'rgba(255,255,255,0.18)' },
  light: { card: '#ffffff', text: '#1c2430', tick: '#4b5563', grid: 'rgba(0,0,0,0.08)', line: 'rgba(0,0,0,0.3)', tipBg: 'rgba(255,255,255,0.98)', tipBorder: 'rgba(0,0,0,0.18)' },
}

export interface ValueFormat { style: 'plain' | 'percent' | 'bps' | 'currency'; currency: string | null; compact: boolean; decimals: number | null }
export const PLAIN: ValueFormat = { style: 'plain', currency: null, compact: false, decimals: null }
const SYMBOL: Record<string, string> = { USD: '$', EUR: '€', JPY: '¥', GBP: '£' }

function decimalsOf(f: ValueFormat): number {
  if (f.decimals != null) return f.decimals
  if (f.style === 'bps' || (f.style === 'currency' && f.currency === 'JPY')) return 0
  return f.compact ? 1 : 2
}

/** One formatter for every number shown (tooltips); axis ticks use axisFormat() with the same options. */
export function formatValue(v: unknown, f: ValueFormat = PLAIN): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '—'
  const d = decimalsOf(f)
  const a = Math.abs(v)
  let num: string
  if (f.compact && (f.style === 'plain' || f.style === 'currency') && a >= 1e3) {
    const [div, unit] = a >= 1e9 ? [1e9, 'B'] : a >= 1e6 ? [1e6, 'M'] : [1e3, 'K']
    num = (a / div).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) + unit
  } else {
    num = a.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })
  }
  const sign = v < 0 && Number(num.replace(/[^0-9.]/g, '')) !== 0 ? '-' : ''
  if (f.style === 'percent') return `${sign}${num}%`
  if (f.style === 'bps') return `${sign}${num} bps`
  if (f.style === 'currency') return `${sign}${SYMBOL[f.currency ?? ''] ?? ''}${num}`
  return `${sign}${num}`
}

/** Plotly axis settings equivalent to a ValueFormat. */
export function axisFormat(f: ValueFormat): Obj {
  const d = decimalsOf(f)
  const out: Obj = { separatethousands: true }
  if (f.compact && (f.style === 'plain' || f.style === 'currency')) {
    out.exponentformat = 'B'
    out.showexponent = 'all'
  } else {
    out.exponentformat = 'none'
    out.tickformat = `,.${d}~f` // thousands separator, up to d decimals, trailing zeros trimmed
  }
  if (f.style === 'percent') out.ticksuffix = '%'
  if (f.style === 'bps') out.ticksuffix = ' bps'
  if (f.style === 'currency') out.tickprefix = SYMBOL[f.currency ?? ''] ?? ''
  return out
}

const FONT = 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'

function merge(a: Obj, b: Obj): Obj {
  const out: Obj = { ...a }
  for (const [k, v] of Object.entries(b)) {
    out[k] = v && typeof v === 'object' && !Array.isArray(v) && typeof a[k] === 'object' && a[k] ? merge(a[k], v) : v
  }
  return out
}

/** One resolved colour per trace (undefined for candlesticks). Named colours win; the rest take free palette slots in order. */
export function resolveColors(traces: Obj[], theme: ThemeName): (string | undefined)[] {
  const named = new Set(traces.map((t) => t.meta?.color).filter(Boolean))
  const pool = COLOR_ORDER.filter((n) => !named.has(n))
  let next = 0
  return traces.map((t) => {
    if (t.type === 'candlestick') return undefined
    const name = t.meta?.color ?? pool[next++ % pool.length]
    return COLORS[theme][name]
  })
}

export interface LayoutOpts {
  rangebreaks: Obj[]; colors: (string | undefined)[]
  formats: { y: ValueFormat; y2: ValueFormat }
  overview: [number, number] | null // y range of the slider's overview plot (full series)
  align: { y?: [number, number]; y2?: [number, number] } | null // fixed y ranges: fitted to the slider window, or aligned on dual axes
  range: [string, string] | null // keep the slider window across re-renders
}

/** Presentation is owned by the viewer: the spec says *what* to plot, the theme says how it looks. */
export function themedLayout(specLayout: Obj, theme: ThemeName, traces: Obj[], o: LayoutOpts): Obj {
  const p = palettes[theme]
  const isDate = (specLayout.xaxis?.type ?? '') === 'date'
  const hasSecondary = traces.some((t) => t.yaxis === 'y2')
  const sl: Obj = { ...specLayout }
  const axis = (extra: Obj = {}): Obj => ({
    gridcolor: p.grid, linecolor: p.line, zeroline: false, automargin: true, fixedrange: true,
    tickfont: { color: p.text, size: 13 },
    title: { font: { color: p.text, size: 15 }, standoff: 14 },
    ...extra,
  })
  // x: fixed bottom margin (room for two-line tick labels such as "Jul 13 / 2026"), otherwise the plot
  // height jumps by a text line whenever the slider changes the label format
  const x = axis({ showline: true, ticks: 'outside', tickcolor: p.line, automargin: false })
  if (isDate) {
    Object.assign(x, {
      hoverformat: '%a %d %b %Y', showspikes: true, spikemode: 'across', spikesnap: 'cursor',
      spikethickness: 1, spikecolor: p.line, spikedash: 'dot',
      // single-line tick labels at every zoom level: Plotly's default switches to two lines ("Jul 13 / 2026"),
      // which pushes the range slider down and shrinks the plot area
      tickformatstops: [
        { dtickrange: [null, 604800000], value: '%d %b %y' },
        { dtickrange: [604800000, 'M1'], value: '%d %b %y' },
        { dtickrange: ['M1', 'M12'], value: '%b %Y' },
        { dtickrange: ['M12', null], value: '%Y' },
      ],
      rangebreaks: o.rangebreaks,
      ...(o.range ? { range: o.range, autorange: false } : {}),
      rangeslider: { visible: true, thickness: 0.1, ...(o.overview ? { yaxis: { rangemode: 'fixed', range: o.overview } } : {}), // overview always shows the full series
         bgcolor: 'rgba(0,0,0,0)', bordercolor: p.grid, borderwidth: 1 },
    })
  }
  const rng = (r?: [number, number]) => (r ? { range: r, autorange: false } : {})
  const base: Obj = {
    autosize: true, paper_bgcolor: p.card, plot_bgcolor: p.card,
    dragmode: false, // no box-zoom/pan: the range slider is the only way to change the window
    font: { family: FONT, color: p.text, size: 13 },
    margin: { t: 84, r: 24, b: isDate ? 64 : 52, l: 24 },
    title: { x: 0, xref: 'container', xanchor: 'left', y: 0.96, yanchor: 'top', font: { size: 19, color: p.text } },
    legend: { orientation: 'h', x: 1, xanchor: 'right', y: 1.02, yanchor: 'bottom', font: { color: p.text, size: 14 }, bgcolor: 'rgba(0,0,0,0)' },
    hoverlabel: { bgcolor: p.tipBg, bordercolor: p.tipBorder, font: { family: FONT, color: p.text, size: 13 }, align: 'left' },
    xaxis: x,
    yaxis: axis({ type: 'linear', ...rng(o.align?.y), ...axisFormat(o.formats.y) }),
    ...(hasSecondary ? { yaxis2: axis({ showgrid: false, type: 'linear', ...rng(o.align?.y2), ...axisFormat(o.formats.y2) }) } : {}),
  }
  const out = merge(sl, base)
  if (specLayout.title?.text) out.title.text = specLayout.title.text
  return out
}

/** '#rrggbb' -> 'rgba(r,g,b,a)' */
const withAlpha = (hex: string, a: number): string => {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`
}

export function themedTrace(t: Obj, theme: ThemeName, color: string | undefined, fmt: ValueFormat, hover?: string[]): Obj {
  const out: Obj = { ...t }
  if (t.type === 'candlestick') {
    // conventional green up / red down
    const { up, down } = CANDLE[theme]
    out.increasing = { line: { color: up, width: 1.3 }, fillcolor: up }
    out.decreasing = { line: { color: down, width: 1.3 }, fillcolor: down }
    out.whiskerwidth = 0.6
    out.yhoverformat = `,.${decimalsOf(fmt)}f`
    out.xhoverformat = '%a %d %b %Y'
  } else if (t.type === 'scatter') {
    const filled = t.fill !== undefined || t.stackgroup !== undefined
    out.line = { width: filled ? 1.8 : 2.5, color, ...(t.line ?? {}) }
    if (filled && color) out.fillcolor = withAlpha(color, t.stackgroup !== undefined ? 0.6 : 0.28)
  } else if (t.type === 'bar') {
    out.marker = { cornerradius: 4, color, ...(t.marker ?? {}) }
  }
  if (hover && !t.hovertemplate) {
    out.hovertext = hover // pre-formatted with formatValue(): units, decimals, compact
    if (t.type === 'bar') out.hovertemplate = '<b>%{x}</b><br>%{fullData.name}<br>%{hovertext}<extra></extra>'
    else if (t.type === 'scatter') out.hovertemplate = '%{hovertext}<extra>%{fullData.name}</extra>'
  }
  return out
}

export const plotConfig = {
  responsive: true,
  displaylogo: false,
  displayModeBar: 'hover' as const,
  modeBarButtons: [['toImage']] as any,
  toImageButtonOptions: { format: 'png' as const, scale: 2 },
  scrollZoom: false,
  doubleClick: false as const,
  showAxisDragHandles: false,
}
