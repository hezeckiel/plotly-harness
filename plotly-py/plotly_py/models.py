from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# Required, human-readable text (axis names and titles must never be blank).
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
# Okabe-Ito based, colorblind-safe. The viewer maps each name to a hex value suited to the theme.
ColumnKind = Literal["date", "number", "category"]
ColorName = Literal["blue", "orange", "green", "pink", "yellow", "sky", "vermillion", "gray"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ValueFormat(_Strict):
    """How numbers on a y axis are displayed (ticks and tooltips). Named options only, no format strings."""
    style: Literal["plain", "percent", "bps", "currency"] = Field(default="plain", description="'plain' 1,234.5 | 'percent' 3.88% (value is already in percent points, not a fraction) | 'bps' 25 bps | 'currency' $1,234.50 (needs `currency`).")
    currency: Literal["USD", "EUR", "JPY", "GBP"] | None = Field(default=None, description="Required when style='currency', forbidden otherwise.")
    compact: bool = Field(default=False, description="Abbreviate large values: 406.8M, 1.2B. Only for style 'plain' or 'currency'.")
    decimals: int | None = Field(default=None, ge=0, le=6, description="Decimal places. Default: 2 (percent, plain), 0 (bps, JPY), 1 (compact).")


class OHLCColumns(_Strict):
    """Column names for a candlestick series."""
    open: str
    high: str
    low: str
    close: str


class SeriesSpec(_Strict):
    dataset: str = Field(description="Dataset name from list_datasets(). Never data values.")
    x: str = Field(description="Column for the x axis: a date column or a category column.")
    y: str | None = Field(default=None, description="Numeric column to plot. Required for line/bar; must be omitted for candlestick.")
    ohlc: OHLCColumns | None = Field(default=None, description="Required for candlestick (and only there): the open/high/low/close columns.")
    label: str = Field(description="Legend name of the series. Must be unique within the chart.")
    axis: Literal["primary", "secondary"] = Field(default="primary", description="'secondary' puts the series on the right-hand y axis (dual-axis charts).")
    group_by: str | None = Field(default=None, description="Optional category column. Creates one trace per distinct value, named '<label> · <value>'.")
    color: ColorName | None = Field(default=None, description="Optional colorblind-safe color name for this series. Omit to get automatic, distinct colors. Not allowed with group_by or candlestick.")
    aggregate: Literal["sum", "mean"] | None = Field(default=None, description="Combine rows sharing the same x value (per group). Needed when x is not unique, e.g. x='market' on a table with one row per month.")


class GraphSpec(_Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$", max_length=64, description="Slug; becomes graphs/<name>.json. Lowercase letters, digits, '_' or '-'.")
    chart_type: Literal["line", "area", "candlestick", "bar"]
    title: Text = Field(description="Chart title. Required, never blank.")
    x_title: Text = Field(description="x axis name. Required, never blank.")
    y_title: Text = Field(description="y axis name, with the unit when known, e.g. 'Rate (%)'. Required, never blank.")
    y2_title: Text | None = Field(default=None, description="Name of the secondary y axis. Required when any series uses axis='secondary'.")
    y_format: ValueFormat = Field(default_factory=ValueFormat, description="Number format/unit of the primary y axis (and candlestick prices).")
    y2_format: ValueFormat | None = Field(default=None, description="Number format/unit of the secondary y axis. Plain if omitted.")
    series: list[SeriesSpec] = Field(min_length=1)
    bar_mode: Literal["group", "stack"] | None = Field(default=None, description="Bar charts only. Defaults to 'group'.")
    area_mode: Literal["overlay", "stack"] | None = Field(default=None, description="Area charts only. 'overlay' (default) draws each series filled down to zero; 'stack' stacks series to show parts of a total (same unit, non-negative).")


class GraphResult(_Strict):
    path: str
    chart_type: str
    trace_count: int
    rows_per_series: dict[str, int] = Field(description="series label -> source rows read for that series")
    warnings: list[str]


class ColumnInfo(_Strict):
    name: str
    dtype: ColumnKind
    values: list[str] | None = Field(default=None, description="Distinct values, for category columns with few of them.")


class DatasetInfo(_Strict):
    name: str
    description: str | None = None
    source: str | None = None
    synthetic: bool = False
    columns: list[ColumnInfo]
    date_range: tuple[str, str] | None
    rows: int
