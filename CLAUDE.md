# CLAUDE.md

Guidance for AI coding agents working in this repository. Read `README.md` for how to run things and `PLAN.md` for status and next steps.

## What this is

A feasibility prototype: an AI harness draws charts by calling a typed tool.

```
agent tool call → Python → graphs/<name>.json (refs, no data) → Vue UI fetches data/*.csv → Plotly.js
```

```
data/         <name>.csv datasets + <name>.json metadata (description, source, synthetic, fetched_at)
graphs/       generated figure specs (written by Python, read by the UI)
plotly-py/    create_graph / list_datasets tool, CLI, dataset scripts, pytest, system_prompt.md
plotly-ui/    Vue 3 + TypeScript + Vite + plotly.js-dist-min viewer
screenshots/  renders of the example graphs
```

Audience for the charts: senior finance professionals. Favour precision, explicit units and sobriety over decoration.

## Hard rules

1. **Real data only.** Never fabricate, estimate or silently substitute data. If a download fails, stop and report it. The only synthetic dataset is `balances` (seed 42) and it must stay flagged `synthetic: true` in `data/balances.json`.
2. **Specs never contain data.** `graphs/*.json` reference a dataset and columns. A test asserts there are no data arrays; keep it passing.
3. **Python decides what to plot, the viewer decides how it looks.** Theme, fonts, colours-to-hex, range slider, weekend gaps, tooltips and number rendering live in `plotly-ui/src/theme.ts` and `GraphView.vue`. Do not push presentation details into the spec.
4. **Never produce a silently blank chart.** A series with nothing to plot (no rows, all-missing values, empty group) is an error in Python (`GraphError`) and an error state in the UI, never an empty plot. Keep both checks in sync.
5. **Every graph needs a title and named axes** (`y2_title` when a secondary axis is used). Enforced in Python and again in the UI.
6. **No zoom.** The range slider is the only way to change the time window. Moving it must never change the plot area's size: keep date ticks on one line and the bottom margin fixed. Do not re-enable box-zoom, pan, wheel zoom or double-click reset.
7. **Colours are names**, not hex, in specs (`blue, orange, green, pink, yellow, sky, vermillion, gray`; Okabe-Ito, colourblind-safe). Candlesticks are fixed green up / red down.
8. **No `rebase` and no log scale.** They were built and then removed on purpose. On dual-axis charts the viewer aligns both lines to start at the same height instead.
9. **Never commit secrets or personal data.** No tokens, `.env` files, absolute home-directory paths, usernames or emails in code, docs, data or screenshots.

## The spec contract (Python ⇄ UI)

A Plotly figure `{data, layout}` plus `name`. Traces have no data arrays; each carries
`meta = {dataset, columns, group, aggregate, color, format}`. The UI fills traces from the CSV: filter by `group`, then aggregate by `x` if `aggregate` is set.

When you add a field to `GraphSpec`:

1. add it to `plotly_py/models.py` (strict: `extra="forbid"`, `Literal`s, no free-form dicts), with a `Field(description=...)`; descriptions are what the model sees;
2. validate it in `plotly_py/tool.py` with a `GraphError` written so an agent can retry (list the valid options);
3. emit it into `meta` and handle it in `plotly-ui/src/GraphView.vue` / `theme.ts`;
4. add pytest cases (valid, invalid) and update an example in `plotly-py/examples/`;
5. update `plotly-py/system_prompt.md` and the README spec section.

Python and the UI must change together; `meta` is a private convention both sides keep in sync.

`plotly-py/system_prompt.md` is the "Graph" section of the harness system prompt. Keep it consistent with the models and validation: if a rule changes in code, change it there too.

## Commands

```bash
# Python (from plotly-py/)
pip install -e '.[dev]'
python scripts/build_datasets.py            # re-download data/ (network; fails loudly, no fallback)
python scripts/build_datasets.py balances   # rebuild only the synthetic dataset (offline)
python -m plotly_py.cli examples/*.json     # GraphSpec -> ../graphs/*.json
pytest                                      # 47 tests

# UI (from plotly-ui/)
pnpm install
pnpm run dev            # http://localhost:3000, strictPort
pnpm run typecheck      # vue-tsc, must be clean
```

`PLOTLY_HARNESS_ROOT` overrides the root the Python tool reads/writes (tests use it).

## Conventions

**Python**
- Type hints everywhere; keep Pyright clean (`typeCheckingMode = "standard"`). No `Any` leaks from pandas: narrow values (e.g. `str(v)`, `ColumnKind` literals).
- `snake_case` functions/variables, `CamelCase` classes, NumPy-style docstrings, `logging` instead of `print` (the CLI's user-facing output is the exception).
- Prefer Polars over pandas in new code. The current prototype still uses pandas (see "Known gaps" in `PLAN.md`); do not mix both in one module.
- Keep dependencies minimal.
- `create_graph` docstrings are tool descriptions for the model: write them for an LLM reader.

**UI**
- Vue 3 `<script setup lang="ts">`, strict TypeScript, no extra UI libraries.
- Dates stay ISO strings (Plotly shifts `Date` objects with time zones).
- Presentation values live in `theme.ts`; keep both dark and light palettes readable (axis text uses the main text colour).

**Data**
- One CSV per dataset: header row, ISO dates, `snake_case` columns. One `data/<name>.json` metadata file per dataset (`description`, `source`, `synthetic`, `fetched_at`).
- Yahoo daily timestamps must be converted with the exchange time zone *name*, not a fixed offset (a fixed offset shifted dates after DST).

## Working in this repo

- **Dev server:** `pnpm run dev` uses a fixed port and Vite refuses a second dev server for the same project. If one is already running, reuse it; never kill processes by port or by name. Only stop a process you started yourself.
- **Browser checks:** drive the UI with Playwright from a directory *outside* the repo so no test tooling or browser binaries end up in it. Verify behaviour in a real browser, not only with type checks.
- **Static build:** `pnpm run build` must stay deployable to a subpath (GitHub Pages): fetch URLs are relative (`graphs/…`, never `/graphs/…`), `base: './'`.
- **Errors for agents:** messages raised by the tool must say what is wrong and what is valid (available columns, datasets, options).
- **Do not commit** `node_modules/`, `dist/`, caches, virtual environments, `.env*`.
- Before finishing a change: `pytest`, `pnpm run typecheck`, and regenerate `graphs/*.json` if the contract changed.
