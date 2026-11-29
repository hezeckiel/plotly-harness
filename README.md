# plotly-harness

Feasibility prototype: can an AI harness produce charts through a tool?

```
agent tool call → Python → graphs/<name>.json (refs, no data) → Vue UI fetches data/*.csv → Plotly.js
```

```
data/        <name>.csv datasets + <name>.json metadata (description, source, synthetic, fetched_at)
graphs/      generated figure specs (written by Python, read by the UI)
plotly-py/   create_graph / list_datasets tool, CLI, dataset scripts, pytest
plotly-ui/   Vue 3 + Vite + plotly.js-dist-min viewer
screenshots/ one render per example graph + an error state
```

## Run

```bash
# Python (micromamba env `py`: python 3.12, plotly, pandas, pydantic 2, pytest)
micromamba create -n py -c conda-forge python=3.12 pandas pydantic=2 pytest plotly requests pip
cd plotly-py && micromamba run -n py pip install -e .
micromamba run -n py python scripts/build_datasets.py            # re-download data/ (needs network; fails loudly, no fallback)
micromamba run -n py python -m plotly_py.cli examples/*.json     # GraphSpec -> ../graphs/*.json
micromamba run -n py pytest                                      # 47 tests

# UI (micromamba env `ui`: nodejs + pnpm)
cd plotly-ui && micromamba run -n ui pnpm install
micromamba run -n ui pnpm run dev                                # http://localhost:3000 (strictPort)
```

Vite serves `../graphs` and `../data` directly (`/graphs/*.json`, `/graphs/index.json`, `/data/*.csv`); nothing is copied. `PLOTLY_HARNESS_ROOT` overrides the root the Python tool reads/writes (used by tests). In dev this is a Vite middleware. `pnpm run build` copies `graphs/` and `data/` into `plotly-ui/dist/` and writes `dist/graphs/index.json`, so the build is a static site. All fetch URLs are relative (`graphs/…`, `data/…`, `base: './'`), so it works under a subpath.

## Deploy (GitHub Pages)
`.github/workflows/pages.yml` builds `plotly-ui` on every push to `main` and deploys `plotly-ui/dist`. Enable it once under Settings → Pages → Source: **GitHub Actions**. The site is `https://<user>.github.io/<repo>/`. Only the viewer is hosted: new charts are created locally with the Python tool and committed (`graphs/*.json`).

## Tool contract

`plotly_py.create_graph(spec: GraphSpec) -> GraphResult` and `list_datasets() -> list[DatasetInfo]` are plain typed functions with docstrings (the docstring is the tool description), registrable with Pydantic AI as-is. Errors are `GraphError` (a `ValueError`) with actionable messages, e.g. `column 'closee' not found in 'spx_ohlcv' (used as y); available: date, open, high, low, close, volume`. For Pydantic AI, wrap as `ModelRetry`.

### Spec JSON (Python/UI contract)
A Plotly figure `{data, layout}` plus `name`. Traces carry no data arrays; each has
`meta = {dataset, columns: {x, y} | {x, open, high, low, close}, group: {column, value} | null, aggregate: "sum"|"mean"|null, color: <name>|null, format: {style, currency, compact, decimals}}`.
The UI fills the trace from the CSV (filtering by `group` first, then aggregating by x if `aggregate` is set).

### Chart types
`line`, `area`, `candlestick`, `bar`. `area` is a line filled down to zero (`fill: tozeroy`); `area_mode: "stack"` stacks series (one axis, same unit, non-negative). Areas need unique x per series (use `aggregate`), and have no secondary axis. Example: `examples/spx_volume_area.json`.

### Deviations from the brief (please review)
- **`aggregate` field added** (`SeriesSpec.aggregate`, `meta.aggregate`). Without it, acceptance graph 4 (`balances` by market, grouped by currency) cannot be drawn: `balances` has one row per month×market×currency, so `x=market` repeats 12× per bar and Plotly would overplot them. The tool now rejects repeated x on bar charts and tells the agent to set `aggregate`. The example plots the mean month-end balance.
- **`ohlc` is a separate field** instead of overloading `y` with a column-or-OHLC union (clearer for a model; mutually exclusive with `y`, enforced).
- `balances` covers 2025 (12 month-ends), not 2026, to avoid future-dated months. Synthetic, seed 42. Currency magnitudes are deliberately the same order (USD ~5e8, EUR ~4.2e8, JPY ~4.6e8) so bars are comparable; this is not FX-realistic. Rebuild only it with `python scripts/build_datasets.py balances` (offline).
- Nothing was committed: the directory is not a git repository and I did not `git init` it.

## UI design
Presentation is owned by the viewer (`plotly-ui/src/theme.ts`, `GraphView.vue`), not the spec:
- **Themes:** dark by default, toggle top right (remembered).
- **Time window only via the range slider** (restyled: muted pill handles, dimmed outside area). Box-zoom, pan, wheel zoom, double-click reset and axis drag handles are disabled. Modebar: PNG download only.
- **Stable layout when the slider moves:** on single-axis charts the y-axis is fitted to the visible window (6% padding; areas keep the zero baseline; stacked areas fit the total), the slider's overview keeps the full series, the date ticks stay on one line at every zoom level and the bottom margin is fixed, so the plot area never changes height. On dual-axis charts the y-axes stay fixed (see below).
- **No weekend/holiday gaps** on business-day data (`rangebreaks`: Sat→Mon plus any weekday missing from every trace). Skipped automatically for data with weekend points or non-daily data.
- **Series selection:** click a legend entry to hide a series, double-click to isolate it (kept across theme switches).
- **Header line:** one muted line (source · period · retrieved date, "synthetic" badge) from `data/<name>.json`, one optional metadata file per dataset next to its CSV (written by `build_datasets.py`); hover it for dataset names and row counts.
- **Units and number formats:** `y_format` / `y2_format` in the spec are typed objects, not format strings: `style` plain | percent (value already in percent points) | bps | currency (+ `currency` USD/EUR/JPY/GBP), optional `compact` (406.8M) and `decimals`. Resolved onto each trace's `meta.format`; the viewer applies it to axis ticks and tooltips. Python rejects inconsistent combinations and warns when `percent` is used on values that look like fractions.
- **Dual-axis alignment:** with a secondary axis, both y ranges are set so the first point of each axis' first series sits at the same height, whatever the scales. Computed from the full series, so the y-axes do not move with the slider (re-fitting to the window squeezed the lines); it is recomputed when a series is hidden or shown from the legend. No rebasing or log scale.
- **Readability and layout:** the plot sits in a padded card.  axis names and tick values in the main text colour (white in dark mode), names 15px, ticks 13px, title 19px, tooltips 13px.
- **Required text:** every graph needs a title and named axes (`y2` too when used): enforced in Python (non-blank `title`/`x_title`/`y_title`, `y2_title` required with a secondary series) and again in the UI (error state otherwise).
- **Colours:** `SeriesSpec.color` takes a *name* (`blue, orange, green, pink, yellow, sky, vermillion, gray`; Okabe-Ito based, colorblind-safe), mapped to theme-specific hex by the viewer so contrast holds in dark and light. Each series needs a different colour; not allowed with `group_by` (groups get automatic, distinct colours) or candlestick (fixed green up / red down). Stored as `meta.color`.

Screenshots in `screenshots/`.

## Verification
- `pytest`: 47 passed (each chart type, group-by expansion, dual axis, main errors, empty-data errors, no-data-arrays assertion, CLI).
- Browser checks (Playwright): drag/double-click/wheel leave the range unchanged; slider drag changes it; on a dual-axis chart both lines start at the same height and the y-axes stay fixed when the slider moves; a hidden series stays hidden after a theme switch; no console errors. `pnpm run typecheck` passes. Dev server on :3000.
- Headless Chromium (Playwright, run from outside the project) loaded each graph through the dropdown and read the drawn traces back from Plotly: `sofr_vs_fed_funds` 2 traces × 225 pts, `spx_vs_gold` 2 × 228, `spx_candlestick` 1 × 228, `balances_by_market` 3 × 3 bars. Screenshots in `screenshots/`. Error states (missing column, missing dataset, spec without `meta`) each show a message instead of a chart (checked in the first iteration; not re-screenshotted after the redesign). **Blank-chart guards:** Python rejects a series with no plottable rows (empty dataset, all-missing `y` or OHLC values, a group with no data); the UI shows an error state for the same case after filtering/aggregation (checked in the browser by serving an emptied CSV and a non-existent group value).

## Findings

**What worked**
- Typed `GraphSpec` with `Literal`s and `extra="forbid"` leaves little room for malformed requests; outputs are tiny (1–2 KB vs. hundreds of KB inline) and the data stays out of the model's context.
- `list_datasets()` including dtypes and category values (`market: CME, ICE, EUREX`) gives the agent what it needs to pick columns and `group_by` without guessing.
- Validation messages that list the available columns/datasets are directly usable for a retry.
- Server-side warnings caught real chart problems the model would not see: the ~80× scale gap between JPY and USD/EUR on one axis, `y2_title` mismatches, repeated x values.
- The UI side is small (~150 lines): fetch once, type columns, filter, `Plotly.react`.

**What was awkward**
- **Spec/meta vs plain Plotly JSON.** The spec is not valid standalone Plotly (traces are empty until the UI fills them), so it can't be opened in any Plotly tool, and `meta` is a private convention both sides must keep in sync (`aggregate` was already one drift). In return the model never emits data. Anything the CSV→trace step needs (filtering, aggregation, resampling, sorting, transforms) must be added to the contract as a typed field; each costs Python + UI + tests, and the list will keep growing.
- Dates are kept as ISO strings in the UI (Date objects shift with timezones in Plotly). Candlesticks show weekend gaps unless `rangebreaks` are set (not exposed).
- Yahoo daily timestamps: a fixed UTC offset shifted gold dates by a day after the March DST switch and broke the `spx_vs_gold` join (194 vs 228 rows). Fixed by using the exchange timezone name. Worth a data-quality check in any real pipeline.
- Mixed magnitudes on one axis (the JPY bars) are only warned about; there is no log-axis or normalisation option.
- Vite's dev server answers unknown paths with `index.html` and HTTP 200, so the static middleware returns real 404s; otherwise a missing dataset parses as a one-column "CSV".

**Fields an LLM is most likely to get wrong**
1. `y` vs `ohlc` for candlestick (puts `close` in `y`); rejected with a message.
2. Bar `x` / `aggregate`: choosing `x=market` on a long-format table and forgetting `aggregate` (now an error); and `sum` vs `mean` for balances (a stock, so `sum` over months is meaningless; the tool can't know).
3. `axis="secondary"` without `y2_title` (or `y2_title` without a secondary series): warning only.
4. `group_by` on a numeric or high-cardinality column (rejected / warned above 20 traces); and the naming `<label> · <value>`, since the model may expect the label to be replaced.
5. `bar_mode` on non-bar charts or `area_mode` on non-area charts (rejected); `stack` for series with different units.
8. Area charts on levels far from zero (rates, index levels): the fill is anchored at zero, so the line looks flat. Not detectable by the tool; covered by the prompt.
6. Column and dataset names: usually fine after `list_datasets()`, but it will invent names (`fed_funds_rate`) if it skips discovery. Wrong-type picks (numeric `volume` as x) are caught.
7. Duplicate series labels (rejected).
