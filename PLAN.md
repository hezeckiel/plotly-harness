# PLAN

Feasibility prototype: can an AI harness produce charts through a tool?

```
agent tool call → Python → graphs/<name>.json (refs, no data) → Vue UI fetches data/*.csv → Plotly.js
```

See `README.md` for run instructions and findings, `CLAUDE.md` for contributor/agent rules, and `plotly-py/system_prompt.md` for the harness prompt section.

## Status

Prototype complete and working. 47 tests pass, the type checks are clean (Pyright on the Python side, `vue-tsc` on the UI side), and all five example graphs render from CSV by reference in a real browser.

| Area | State |
|---|---|
| `create_graph(spec) -> GraphResult`, `list_datasets()`, CLI | Done. Strict pydantic v2 models, agent-readable errors and warnings. |
| Datasets | Done. Real 2026 YTD data (Yahoo Finance, FRED) + synthetic `balances`; per-dataset metadata JSON. |
| UI viewer | Done. Dark/light, range slider, PNG-only modebar, legend selection, hidden weekend/holiday gaps, units and formats, softer slider, light header. |
| Harness prompt | Drafted: `plotly-py/system_prompt.md` ("Graph" section). Not yet exercised with a real model. |
| Acceptance graphs | `sofr_vs_fed_funds`, `spx_vs_gold` (dual axis), `spx_candlestick`, `balances_by_market`, plus `spx_volume_area` (area chart, added after the brief). |

## Contract and decisions

**Spec** = Plotly `{data, layout}` + `name`. Traces carry no data; each has `meta = {dataset, columns, group, aggregate, color, format}`. The UI fills traces from the CSV (filter by `group`, then aggregate by `x`).

Deviations from the original brief:
- `aggregate` (`sum`/`mean`) added: the `balances` bar chart is impossible without it (repeated `x`).
- `ohlc` is a separate field instead of overloading `y`.
- Three further required/typed inputs: `title`/`x_title`/`y_title` are mandatory (`y2_title` with a secondary axis); `color` is a colour *name*; `y_format`/`y2_format` are typed objects, not format strings.
- `balances` covers 2025 (12 month-ends), with currency magnitudes of the same order so bars are comparable (not FX-realistic).

Product decisions made during design review:
- **Viewer owns presentation.** Theme, slider, gaps, tooltips live in `plotly-ui`; the spec says only what to plot.
- **No zoom** (box, pan, wheel, double-click): the range slider is the only time control.
- **Dark by default**, toggle remembered.
- **Colourblind-safe** Okabe-Ito colour names mapped to per-theme hex; candlesticks stay green/red.
- **Dual axis**: both lines start at the same height at the start of the data. Fixed from the full series: re-fitting on every slider move squeezed the lines, so the y-axes stay put when the slider moves.
- **Slider behaviour:** single-axis charts fit the y-axis to the visible window; dual-axis charts keep fixed, aligned ranges; the plot height never changes (single-line date ticks, fixed bottom margin).
- **Removed on request:** 1M/3M/6M/YTD/All buttons, rebase-to-100, log scale.

## Known gaps

- **Area charts** are anchored at zero (Plotly `tozeroy`), so rates or index levels look flat. The prompt tells the agent to avoid this; the tool cannot detect it. Stacked area charts were checked in a browser with a spec generated outside the repo; only the overlay example is committed.
- **Polars / env convention.** Python code uses pandas and a micromamba env named `py`; the workspace convention is Polars and a different env. Port `plotly_py/` and `scripts/` to Polars (pytest should keep passing unchanged), then drop `pandas`/`pandas-stubs` from `pyproject.toml`.
- **No agent run yet.** The system prompt and tool descriptions are untested with a real model. The field-error list in the README is a prediction.
- **Python/UI drift risk.** `meta` is a private convention; there is no shared schema file. Options: generate a JSON Schema from the pydantic models and validate in the UI, or a contract test fed by `graphs/*.json`.
- **Viewer tests are manual.** UI checks were run with a Playwright script kept outside the repo; they are not part of CI.
- **Static viewer only.** GitHub Pages hosts the viewer and the committed `graphs/` and `data/`; the Python tool does not run there (new charts are generated locally and committed).
- **Screenshots** do not cover the error states after the redesign.
- **Blank-chart guards are covered only for empty data.** Python and the UI now reject series with nothing to plot (empty dataset, all-missing `y`/OHLC, empty group). Still untested: odd date data hiding every point via `rangebreaks`, and the aligned dual-axis range on flat series (the line may be hard to see). Add both to the viewer smoke test (step 3).

## Next steps

Ordered; each is independent.

1. **Run it with a real model.** Register `list_datasets`/`create_graph` with an agent, feed `system_prompt.md`, run ~20 prompts (easy, ambiguous, impossible data), record which fields it gets wrong, and update README findings and the prompt.
2. **Polars port** (see above).
3. **CI on GitHub**: `pytest` + Pyright + `pnpm run typecheck` on every push; add a headless viewer smoke test (each graph renders, no console errors).
4. **Shared schema** between Python and the UI (JSON Schema export + validation).
5. **Selected-window readout** (optional): % change over the slider window and basis-point change in tooltips for rate charts.
6. **Open design questions** (unanswered): hollow down-candles, a colour-vision simulation check, brand colours.

## Before the first push to GitHub

- Initialise the repository (`git init`) from `plotly-harness/` so that this directory is the root; nothing has been committed yet.
- `.gitignore` excludes `node_modules/`, `dist/`, caches, virtual environments and `.env*`. Run `git status` and check that no large or private file is staged.
- No secrets are required to run anything. `scripts/build_datasets.py` uses public endpoints only; keep it that way.
- **Data licence:** `data/` holds Yahoo Finance and FRED data. Check their terms before making the repository public; if redistribution is not allowed, keep `data/*.csv` out of git and commit only the build script and metadata.
- Add a `LICENSE` file of your choice.
- Check there are no absolute local paths, usernames or emails in code, docs or screenshots.
- Commit the example specs and generated `graphs/*.json`, since they are the acceptance artefacts.

## Out of scope

Authentication, deployment, Pydantic AI agent integration (until step 1 above), and chart types beyond line, area, candlestick and bar.
