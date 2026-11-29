from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

from .errors import GraphError
from .models import ColumnInfo, ColumnKind, DatasetInfo, GraphResult, GraphSpec, SeriesSpec, ValueFormat

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_GROUPS = 20
CATEGORY_LISTING_LIMIT = 20


def _root() -> Path:
    return Path(os.environ.get("PLOTLY_HARNESS_ROOT") or Path(__file__).resolve().parents[2])


def _dtype(s: pd.Series) -> ColumnKind:
    if pd.api.types.is_numeric_dtype(s):
        return "number"
    vals = s.dropna().astype(str)
    if len(vals) and vals.map(lambda v: bool(_ISO.match(str(v)))).all():
        return "date"
    return "category"


def _dataset_names() -> list[str]:
    return sorted(p.stem for p in (_root() / "data").glob("*.csv"))


def _load(name: str) -> pd.DataFrame:
    path = _root() / "data" / f"{name}.csv"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or not path.is_file():
        raise GraphError(f"dataset '{name}' not found; available: {', '.join(_dataset_names())}")
    return pd.read_csv(path)


def _read_meta(name: str) -> dict:
    """Optional metadata (description, source, synthetic, fetched_at) from data/<name>.json."""
    p = _root() / "data" / f"{name}.json"
    return json.loads(p.read_text()) if p.is_file() else {}


def list_datasets() -> list[DatasetInfo]:
    """List the datasets available for charting, with description, source, columns, dtypes, date range and row count.

    Call this first. Dtypes are 'date' (ISO YYYY-MM-DD), 'number' or 'category'. Category columns
    list their distinct values when there are few of them.
    """
    out = []
    for name in _dataset_names():
        df = _load(name)
        cols, date_range = [], None
        for c in df.columns:
            dt = _dtype(df[c])
            values = None
            if dt == "category" and df[c].nunique() <= CATEGORY_LISTING_LIMIT:
                values = [str(v) for v in df[c].dropna().unique()]
            cols.append(ColumnInfo(name=c, dtype=dt, values=values))
            if dt == "date" and date_range is None:
                date_range = (str(df[c].min()), str(df[c].max()))
        meta = _read_meta(name)
        out.append(DatasetInfo(name=name, description=meta.get("description"), source=meta.get("source"),
                               synthetic=bool(meta.get("synthetic", False)), columns=cols, date_range=date_range, rows=len(df)))
    return out


def _check_column(df: pd.DataFrame, ds: str, col: str, role: str, want: tuple[ColumnKind, ...]) -> None:
    if col not in df.columns:
        raise GraphError(f"column '{col}' not found in '{ds}' (used as {role}); available: {', '.join(df.columns)}")
    dt = _dtype(df[col])
    if dt not in want:
        raise GraphError(f"column '{col}' in '{ds}' has type '{dt}' but {role} needs {' or '.join(want)}. "
                         f"Columns of that type: {', '.join(c for c in df.columns if _dtype(df[c]) in want) or 'none'}")


def _validate_shape(spec: GraphSpec) -> None:
    for axis_name, fmt in (("y_format", spec.y_format), ("y2_format", spec.y2_format)):
        if fmt is None:
            continue
        if fmt.style == "currency" and fmt.currency is None:
            raise GraphError(f"{axis_name}: style 'currency' needs currency (USD, EUR, JPY or GBP)")
        if fmt.style != "currency" and fmt.currency is not None:
            raise GraphError(f"{axis_name}: currency is only valid with style 'currency'; drop it or change the style")
        if fmt.compact and fmt.style in ("percent", "bps"):
            raise GraphError(f"{axis_name}: compact is only valid with style 'plain' or 'currency'")
    labels = [s.label for s in spec.series]
    colors = [s.color for s in spec.series if s.color]
    if len(set(colors)) != len(colors):
        raise GraphError(f"each series needs a different color (colorblind readability); got {colors}")
    if any(s.axis == "secondary" for s in spec.series) and not spec.y2_title:
        raise GraphError("series use axis='secondary' so y2_title (the name of the right-hand axis) is required")
    if len(set(labels)) != len(labels):
        raise GraphError(f"series labels must be unique; got {labels}")
    if spec.bar_mode and spec.chart_type != "bar":
        raise GraphError(f"bar_mode is only valid for chart_type 'bar', not '{spec.chart_type}'; omit it")
    if spec.area_mode and spec.chart_type != "area":
        raise GraphError(f"area_mode is only valid for chart_type 'area', not '{spec.chart_type}'; omit it")
    if spec.area_mode == "stack" and any(s.axis == "secondary" for s in spec.series):
        raise GraphError("stacked areas must share one axis: drop axis='secondary' or use area_mode 'overlay'")
    for s in spec.series:
        where = f"series '{s.label}'"
        if s.color and s.group_by:
            raise GraphError(f"{where}: color cannot be combined with group_by (each group gets its own automatic color); drop one")
        if spec.chart_type == "candlestick":
            if s.color:
                raise GraphError(f"{where}: color is not supported for candlestick (up/down colors are fixed: green/red)")
            if s.ohlc is None:
                raise GraphError(f"{where}: chart_type 'candlestick' needs ohlc={{open,high,low,close}} columns")
            if s.y is not None:
                raise GraphError(f"{where}: candlestick uses 'ohlc', not 'y'; omit y")
            if s.group_by or s.aggregate:
                raise GraphError(f"{where}: group_by/aggregate are not supported for candlestick")
            if s.axis == "secondary":
                raise GraphError(f"{where}: secondary axis is not supported for candlestick")
        else:
            if s.y is None:
                raise GraphError(f"{where}: chart_type '{spec.chart_type}' needs 'y' (a numeric column)")
            if s.ohlc is not None:
                raise GraphError(f"{where}: 'ohlc' is only valid for candlestick; use 'y'")
            if spec.chart_type in ("bar", "area") and s.axis == "secondary":
                raise GraphError(f"{where}: secondary axis is not supported for {spec.chart_type} charts; use chart_type 'line'")


def _trace(spec: GraphSpec, s: SeriesSpec, name: str, cols: dict, group: dict | None, fmt: ValueFormat):
    meta = {"dataset": s.dataset, "columns": cols, "group": group, "aggregate": s.aggregate, "color": s.color,
            "format": fmt.model_dump()}
    yaxis = "y2" if s.axis == "secondary" else "y"
    if spec.chart_type == "line":
        return go.Scatter(mode="lines", name=name, yaxis=yaxis, meta=meta)
    if spec.chart_type == "area":
        if spec.area_mode == "stack":
            return go.Scatter(mode="lines", name=name, yaxis=yaxis, meta=meta, stackgroup="one")
        return go.Scatter(mode="lines", name=name, yaxis=yaxis, meta=meta, fill="tozeroy")
    if spec.chart_type == "bar":
        return go.Bar(name=name, meta=meta)
    return go.Candlestick(name=name, meta=meta)


def create_graph(spec: GraphSpec) -> GraphResult:
    """Create a chart (line, area, candlestick or bar) and save it as graphs/<name>.json.

    Data is NEVER passed in: each series names a `dataset` and its columns, and the viewer loads
    the values itself. Call list_datasets() first to see valid dataset and column names.

    chart_type:
      - 'line': each series needs `x` (date or category column) and `y` (numeric column). Use
        axis='secondary' (plus y2_title) to plot series with very different scales on a right axis.
      - 'candlestick': each series needs `x` (date column) and `ohlc` (open/high/low/close columns);
        do not set `y`.
      - 'area': like 'line' (x = date column, y = numeric) but filled down to zero, so the baseline must be
        meaningful (volumes, balances, exposures; not rates or index levels). `area_mode` is 'overlay'
        (default) or 'stack' (parts of one total: same unit, non-negative, one axis). No secondary axis.
      - 'bar': each series needs `x` and `y`; `bar_mode` is 'group' (default) or 'stack'.
    title, x_title and y_title are mandatory and must be meaningful (include units in y_title);
      y2_title is mandatory when any series uses axis='secondary'.
    y_format / y2_format (optional): number format and unit of the primary / secondary y axis, as a
      typed object: style 'plain' | 'percent' (value already in percent points) | 'bps' | 'currency'
      (+ currency USD/EUR/JPY/GBP), optional compact (406.8M) and decimals. Use it so ticks and
      tooltips show units, e.g. rates {"style": "percent"}; prices {"style": "currency", "currency": "USD"}.
    color (optional, per series): one of blue, orange, green, pink, yellow, sky, vermillion, gray.
      Colorblind-safe; each series must use a different one. Omit it for automatic colors. Not
      allowed with group_by or candlestick.
    group_by: a category column; draws one trace per distinct value (e.g. one line per currency).
    aggregate ('sum'|'mean'): needed when several rows share the same x value, e.g. bars with
      x='market' on a table that has one row per month; rows are combined per x (and per group).
    Raises GraphError with a message describing what to fix; correct the spec and call again.
    Returns the output path, trace count, source rows per series and any warnings (read them).
    """
    _validate_shape(spec)
    warnings: list[str] = []
    fig = go.Figure()
    rows_per_series: dict[str, int] = {}
    x_kinds: set[str] = set()
    axis_scales: dict[str, list[tuple[str, float]]] = {}

    for s in spec.series:
        df = _load(s.dataset)
        if len(df) == 0:
            raise GraphError(f"dataset '{s.dataset}' has no rows; nothing to plot (series '{s.label}')")
        if spec.chart_type == "candlestick":
            if s.ohlc is None:  # already rejected by _validate_shape; narrows the type
                raise GraphError(f"series '{s.label}': candlestick needs ohlc columns")
            ohlc = s.ohlc.model_dump()
            cols = {"x": s.x, **ohlc}
            _check_column(df, s.dataset, s.x, "x of a candlestick", ("date",))
            for k, c in ohlc.items():
                _check_column(df, s.dataset, c, f"ohlc.{k}", ("number",))
        else:
            if s.y is None:  # already rejected by _validate_shape; narrows the type
                raise GraphError(f"series '{s.label}': needs 'y'")
            cols = {"x": s.x, "y": s.y}
            _check_column(df, s.dataset, s.x, "x", ("date", "category"))
            _check_column(df, s.dataset, s.y, "y", ("number",))
        if s.group_by:
            _check_column(df, s.dataset, s.group_by, "group_by", ("category",))
        fmt = (spec.y2_format if s.axis == "secondary" else spec.y_format) or ValueFormat()
        x_kinds.add(_dtype(df[s.x]))
        if fmt.style == "percent" and s.y is not None and 0 < df[s.y].abs().max() <= 1:
            warnings.append(f"series '{s.label}': percent format prints values as-is with a % sign (no x100), but |max| is "
                            f"{float(df[s.y].abs().max()):.3g}; if the values are fractions (0.05 = 5%) they will read as 0.05%")
        rows_per_series[s.label] = len(df)

        if s.group_by:
            values = [str(v) for v in df[s.group_by].dropna().unique()]
            if len(values) > MAX_GROUPS:
                warnings.append(f"series '{s.label}': group_by '{s.group_by}' creates {len(values)} traces; chart may be unreadable")
            parts = [(f"{s.label} · {v}", {"column": s.group_by, "value": v}, df[df[s.group_by].astype(str) == v]) for v in values]
        else:
            parts = [(s.label, None, df)]

        if not parts:
            raise GraphError(f"series '{s.label}': group_by '{s.group_by}' has no values in '{s.dataset}'; pick another category column")
        plot_cols = [c for k, c in cols.items()]  # x plus y, or x plus open/high/low/close
        for name, group, sub in parts:
            if len(sub.dropna(subset=plot_cols)) == 0:
                raise GraphError(f"series '{name}' has nothing to plot: no row has values in all of: {', '.join(dict.fromkeys(plot_cols))}. Use columns that contain data (see list_datasets())")
            fig.add_trace(_trace(spec, s, name, cols, group, fmt))
            if spec.chart_type != "candlestick":
                if not s.aggregate and sub[s.x].duplicated().any():
                    msg = (f"series '{name}': x column '{s.x}' has repeated values ({int(sub[s.x].duplicated().sum())} duplicates) "
                           f"in '{s.dataset}'; set aggregate='sum' or 'mean', or group_by another column")
                    if spec.chart_type in ("bar", "area"):
                        raise GraphError(msg)
                    warnings.append(msg)
                if sub[s.y].isna().any():
                    warnings.append(f"series '{name}': {int(sub[s.y].isna().sum())} missing values in '{s.y}' (gaps)")
                if spec.chart_type == "area" and spec.area_mode == "stack" and (sub[s.y] < 0).any():
                    warnings.append(f"series '{name}': negative values in a stacked area; stacks of mixed signs are misleading")
                med = float(sub[s.y].abs().median()) if len(sub) else 0.0
                axis_scales.setdefault(s.axis, []).append((name, med))

    for axis, items in axis_scales.items():
        meds = [m for _, m in items if m > 0]
        if len(meds) > 1 and max(meds) / min(meds) > 20:
            warnings.append(f"traces on the {axis} axis differ in scale by >20x (typical magnitudes: "
                            + ", ".join(f"{n}={m:.3g}" for n, m in items)
                            + "); the smaller ones may look flat. Consider axis='secondary' or separate charts")
    uses_secondary = any(s.axis == "secondary" for s in spec.series)
    if spec.y2_title and not uses_secondary:
        warnings.append("y2_title is set but no series uses axis='secondary'; it is ignored")
    if spec.y2_format and not uses_secondary:
        warnings.append("y2_format is set but no series uses axis='secondary'; it is ignored")
    if len(x_kinds) > 1:
        warnings.append(f"series mix x column types {sorted(x_kinds)}; the x axis may not line up")

    xaxis = {"title": {"text": spec.x_title}, "type": "date" if x_kinds == {"date"} else "category" if x_kinds == {"category"} else "-"}
    fig.update_layout(
        title={"text": spec.title}, xaxis=xaxis, yaxis={"title": {"text": spec.y_title}},
        hovermode="x unified" if spec.chart_type != "bar" else "closest",
        legend={"orientation": "h", "y": -0.2}, margin={"t": 60, "r": 60, "b": 40, "l": 70},
        colorway=["#2a6fdb", "#e8833a", "#2a9d6f", "#c0392b", "#8e6bbf", "#7f8c8d"],
    )
    if uses_secondary:
        fig.update_layout(yaxis2={"title": {"text": spec.y2_title or ""}, "overlaying": "y", "side": "right", "showgrid": False})
    if spec.chart_type == "bar":
        fig.update_layout(barmode=spec.bar_mode or "group")

    fj = fig.to_plotly_json()
    fj["layout"].pop("template", None)
    doc = {"name": spec.name, "data": fj["data"], "layout": fj["layout"]}
    out = _root() / "graphs" / f"{spec.name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, default=str) + "\n")
    return GraphResult(path=str(out), chart_type=spec.chart_type, trace_count=len(doc["data"]),
                       rows_per_series=rows_per_series, warnings=warnings)
