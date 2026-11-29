import json
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from plotly_py import GraphError, GraphSpec, create_graph, list_datasets
from plotly_py.cli import main as cli_main

REAL_DATA = Path(__file__).resolve().parents[2] / "data"
DATA_KEYS = {"x", "y", "open", "high", "low", "close", "z", "text"}


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    shutil.copytree(REAL_DATA, tmp_path / "data")
    monkeypatch.setenv("PLOTLY_HARNESS_ROOT", str(tmp_path))
    return tmp_path


def spec(**kw):
    base = dict(name="t", chart_type="line", title="T", x_title="X", y_title="Y",
                series=[dict(dataset="sofr_vs_fed_funds", x="date", y="sofr", label="SOFR")])
    base.update(kw)
    return GraphSpec.model_validate(base)


def load(root, name="t"):
    return json.loads((root / "graphs" / f"{name}.json").read_text())


def assert_no_data(doc):
    for tr in doc["data"]:
        assert not DATA_KEYS & tr.keys(), tr.keys()
        assert {"dataset", "columns", "group"} <= tr["meta"].keys()
    # no numeric array anywhere in the file
    def walk(o):
        if isinstance(o, list) and len(o) > 20:
            raise AssertionError("long array in output")
        for v in (o.values() if isinstance(o, dict) else o if isinstance(o, list) else []):
            walk(v)
    walk(doc)


def test_line_multi(root):
    r = create_graph(spec(series=[
        dict(dataset="sofr_vs_fed_funds", x="date", y="sofr", label="SOFR"),
        dict(dataset="sofr_vs_fed_funds", x="date", y="fed_funds", label="EFFR")]))
    doc = load(root)
    assert r.trace_count == 2 and r.chart_type == "line" and not r.warnings
    assert doc["name"] == "t" and "schema_version" not in doc
    assert doc["data"][0]["type"] == "scatter"
    assert doc["data"][1]["meta"] == {"dataset": "sofr_vs_fed_funds", "columns": {"x": "date", "y": "fed_funds"},
                                      "group": None, "aggregate": None, "color": None,
                                      "format": {"style": "plain", "currency": None, "compact": False, "decimals": None}}
    assert r.rows_per_series["SOFR"] > 100
    assert_no_data(doc)


def test_dual_axis(root):
    create_graph(spec(y2_title="Gold", series=[
        dict(dataset="spx_vs_gold", x="date", y="spx_close", label="SPX"),
        dict(dataset="spx_vs_gold", x="date", y="gold_close", label="Gold", axis="secondary")]))
    doc = load(root)
    assert [t["yaxis"] for t in doc["data"]] == ["y", "y2"]
    assert doc["layout"]["yaxis2"]["overlaying"] == "y" and doc["layout"]["yaxis2"]["side"] == "right"
    assert_no_data(doc)


def test_candlestick(root):
    create_graph(spec(chart_type="candlestick", series=[dict(
        dataset="spx_ohlcv", x="date", label="SPX", ohlc=dict(open="open", high="high", low="low", close="close"))]))
    doc = load(root)
    assert doc["data"][0]["type"] == "candlestick"
    assert doc["data"][0]["meta"]["columns"] == {"x": "date", "open": "open", "high": "high", "low": "low", "close": "close"}
    assert_no_data(doc)


def test_bar_group_by_expansion(root):
    r = create_graph(spec(chart_type="bar", bar_mode="stack", series=[dict(
        dataset="balances", x="market", y="balance", label="Bal", group_by="currency", aggregate="mean")]))
    doc = load(root)
    assert r.trace_count == 3 and doc["layout"]["barmode"] == "stack"
    assert [t["name"] for t in doc["data"]] == ["Bal · USD", "Bal · EUR", "Bal · JPY"]
    assert doc["data"][2]["meta"]["group"] == {"column": "currency", "value": "JPY"}
    assert not any("differ in scale" in w for w in r.warnings)  # balances are now comparable
    assert_no_data(doc)


def test_scale_warning(root):
    r = create_graph(spec(series=[dict(dataset="spx_ohlcv", x="date", y="volume", label="Vol"),
                                  dict(dataset="spx_ohlcv", x="date", y="close", label="Close")]))
    assert any("differ in scale" in w for w in r.warnings)


def test_group_by_line_one_trace_per_value(root):
    r = create_graph(spec(series=[dict(dataset="balances", x="date", y="balance", label="B", group_by="currency")]))
    # (market,currency) repeat per date -> duplicate-x warning, not an error, for lines
    assert r.trace_count == 3 and any("repeated values" in w for w in r.warnings)


def test_error_unknown_dataset():
    with pytest.raises(GraphError, match=r"dataset 'nope' not found; available: .*spx_ohlcv"):
        create_graph(spec(series=[dict(dataset="nope", x="date", y="a", label="a")]))


def test_error_missing_column():
    with pytest.raises(GraphError, match=r"column 'closee' not found in 'spx_ohlcv'.*available: date, open"):
        create_graph(spec(series=[dict(dataset="spx_ohlcv", x="date", y="closee", label="a")]))


def test_error_y_not_numeric():
    with pytest.raises(GraphError, match=r"'market' in 'balances' has type 'category' but y needs number"):
        create_graph(spec(series=[dict(dataset="balances", x="date", y="market", label="a")]))


def test_error_x_numeric():
    with pytest.raises(GraphError, match=r"x needs date or category"):
        create_graph(spec(series=[dict(dataset="spx_ohlcv", x="volume", y="close", label="a")]))


def test_error_candlestick_needs_ohlc():
    with pytest.raises(GraphError, match="needs ohlc"):
        create_graph(spec(chart_type="candlestick", series=[dict(dataset="spx_ohlcv", x="date", y="close", label="a")]))


def test_error_line_with_ohlc():
    with pytest.raises(GraphError, match="only valid for candlestick"):
        create_graph(spec(series=[dict(dataset="spx_ohlcv", x="date", y="close", label="a",
                                       ohlc=dict(open="open", high="high", low="low", close="close"))]))


def test_error_bar_mode_on_line():
    with pytest.raises(GraphError, match="bar_mode is only valid"):
        create_graph(spec(bar_mode="stack"))


def test_error_bar_duplicate_x_needs_aggregate():
    with pytest.raises(GraphError, match="aggregate"):
        create_graph(spec(chart_type="bar", series=[dict(dataset="balances", x="market", y="balance", label="b")]))


def test_error_duplicate_labels():
    with pytest.raises(GraphError, match="unique"):
        create_graph(spec(series=[dict(dataset="sofr", x="date", y="rate", label="a"),
                                  dict(dataset="fed_funds", x="date", y="rate", label="a")]))


def test_error_group_by_numeric():
    with pytest.raises(GraphError, match="group_by"):
        create_graph(spec(series=[dict(dataset="balances", x="date", y="balance", label="a", group_by="balance")]))


def test_pydantic_rejects_bad_input():
    with pytest.raises(ValidationError):
        spec(chart_type="pie")
    with pytest.raises(ValidationError):
        spec(name="Bad Name!")
    with pytest.raises(ValidationError):
        spec(series=[dict(dataset="sofr", x="date", y="rate", label="a", data=[1, 2])])  # no data by value


def test_error_secondary_needs_y2_title():
    with pytest.raises(GraphError, match="y2_title"):
        create_graph(spec(series=[dict(dataset="sofr", x="date", y="rate", label="a", axis="secondary")]))


def test_y2_title_unused_warns():
    r = create_graph(spec(y2_title="Right"))
    assert any("y2_title is set" in w for w in r.warnings)


@pytest.mark.parametrize("field", ["title", "x_title", "y_title"])
def test_titles_required_and_not_blank(field):
    with pytest.raises(ValidationError):
        spec(**{field: "   "})


def test_color_in_meta(root):
    create_graph(spec(series=[dict(dataset="sofr_vs_fed_funds", x="date", y="sofr", label="a", color="vermillion"),
                              dict(dataset="sofr_vs_fed_funds", x="date", y="fed_funds", label="b")]))
    doc = load(root)
    assert [t["meta"]["color"] for t in doc["data"]] == ["vermillion", None]


def test_color_errors():
    with pytest.raises(ValidationError):
        spec(series=[dict(dataset="sofr", x="date", y="rate", label="a", color="#ff0000")])  # names only
    with pytest.raises(GraphError, match="different color"):
        create_graph(spec(series=[dict(dataset="sofr_vs_fed_funds", x="date", y="sofr", label="a", color="blue"),
                                  dict(dataset="sofr_vs_fed_funds", x="date", y="fed_funds", label="b", color="blue")]))
    with pytest.raises(GraphError, match="group_by"):
        create_graph(spec(series=[dict(dataset="balances", x="market", y="balance", label="a", color="blue",
                                       group_by="currency", aggregate="mean")], chart_type="bar"))
    with pytest.raises(GraphError, match="candlestick"):
        create_graph(spec(chart_type="candlestick", series=[dict(dataset="spx_ohlcv", x="date", label="a", color="blue",
                          ohlc=dict(open="open", high="high", low="low", close="close"))]))


def test_list_datasets():
    ds = {d.name: d for d in list_datasets()}
    assert {"spx_ohlcv", "gold_ohlcv", "sofr", "fed_funds", "spx_vs_gold", "sofr_vs_fed_funds", "balances"} <= ds.keys()
    b = ds["balances"]
    assert b.source is not None and ds["sofr"].source is not None
    assert b.synthetic and "Synthetic" in b.source and not ds["sofr"].synthetic and "FRED" in ds["sofr"].source
    assert b.rows == 108 and b.date_range == ("2025-01-31", "2025-12-31")
    cols = {c.name: c for c in b.columns}
    assert cols["market"].values == ["CME", "ICE", "EUREX"] and cols["balance"].dtype == "number" and cols["date"].dtype == "date"


def test_cli(root, tmp_path, capsys):
    p = tmp_path / "s.json"
    p.write_text(spec().model_dump_json())
    assert cli_main([str(p)]) == 0
    assert (root / "graphs" / "t.json").exists()
    p.write_text(spec(series=[dict(dataset="x", x="date", y="a", label="a")]).model_dump_json())
    assert cli_main([str(p)]) == 1
    assert "not found" in capsys.readouterr().err


def test_list_datasets_without_metadata_file(root):
    (root / "data" / "sofr.json").unlink()
    ds = {d.name: d for d in list_datasets()}
    assert ds["sofr"].source is None and not ds["sofr"].synthetic


def test_format_resolved_into_meta(root):
    create_graph(spec(y_format=dict(style="percent", decimals=2), y2_format=dict(style="currency", currency="USD"),
                      y2_title="Gold", series=[
        dict(dataset="spx_vs_gold", x="date", y="spx_close", label="SPX"),
        dict(dataset="spx_vs_gold", x="date", y="gold_close", label="Gold", axis="secondary")]))
    f = [t["meta"]["format"] for t in load(root)["data"]]
    assert f[0] == {"style": "percent", "currency": None, "compact": False, "decimals": 2}
    assert f[1]["style"] == "currency" and f[1]["currency"] == "USD"


def test_default_format_is_plain(root):
    create_graph(spec())
    assert load(root)["data"][0]["meta"]["format"]["style"] == "plain"


@pytest.mark.parametrize("fmt, match", [
    (dict(style="currency"), "needs currency"),
    (dict(style="plain", currency="USD"), "only valid with style 'currency'"),
    (dict(style="percent", compact=True), "compact is only valid"),
])
def test_format_errors(fmt, match):
    with pytest.raises(GraphError, match=match):
        create_graph(spec(y_format=fmt))


def test_format_rejects_free_form():
    with pytest.raises(ValidationError):
        spec(y_format=dict(style="plain", pattern=",.2f"))
    with pytest.raises(ValidationError):
        spec(y_format=dict(style="euros"))
    with pytest.raises(ValidationError):
        spec(y_format=dict(decimals=9))


def test_percent_on_fractions_warns(root):
    # synthetic check: a column with |max| <= 1 formatted as percent
    (root / "data" / "frac.csv").write_text("date,r\n2026-01-01,0.01\n2026-01-02,0.05\n")
    r = create_graph(spec(y_format=dict(style="percent"), series=[dict(dataset="frac", x="date", y="r", label="r")]))
    assert any("fractions" in w for w in r.warnings)


def test_y2_format_unused_warns(root):
    r = create_graph(spec(y2_format=dict(style="bps")))
    assert any("y2_format is set" in w for w in r.warnings)


def _write_csv(root, name, text):
    (root / "data" / f"{name}.csv").write_text(text)


def test_error_series_all_missing(root):
    _write_csv(root, "empty_y", "date,v\n2026-01-02,\n2026-01-05,\n")
    with pytest.raises(GraphError, match="nothing to plot"):
        create_graph(spec(series=[dict(dataset="empty_y", x="date", y="v", label="V")]))
    assert not (root / "graphs" / "t.json").exists()


def test_error_dataset_without_rows(root):
    _write_csv(root, "no_rows", "date,v\n")
    with pytest.raises(GraphError, match="has no rows"):
        create_graph(spec(series=[dict(dataset="no_rows", x="date", y="v", label="V")]))


def test_error_group_with_only_missing_values(root):
    _write_csv(root, "grp", "date,k,v\n2026-01-02,A,\n2026-01-05,A,\n2026-01-02,B,1\n")
    with pytest.raises(GraphError, match=r"series 'V · A' has nothing to plot"):
        create_graph(spec(series=[dict(dataset="grp", x="date", y="v", label="V", group_by="k")]))


def test_error_group_by_column_empty(root):
    _write_csv(root, "nogrp", "date,k,v\n2026-01-02,,1\n2026-01-05,,2\n")
    with pytest.raises(GraphError):  # an all-empty column is not a category column or has no values
        create_graph(spec(series=[dict(dataset="nogrp", x="date", y="v", label="V", group_by="k")]))


def test_error_candlestick_missing_ohlc_values(root):
    _write_csv(root, "bad_ohlc", "date,open,high,low,close\n2026-01-02,1,2,0.5,\n2026-01-05,1,2,0.5,\n")
    with pytest.raises(GraphError, match="nothing to plot"):
        create_graph(spec(chart_type="candlestick", series=[dict(dataset="bad_ohlc", x="date", label="C",
                         ohlc=dict(open="open", high="high", low="low", close="close"))]))


def test_partial_missing_values_still_ok(root):
    _write_csv(root, "some", "date,v\n2026-01-02,\n2026-01-05,2\n")
    r = create_graph(spec(series=[dict(dataset="some", x="date", y="v", label="V")]))
    assert any("missing values" in w for w in r.warnings)


def test_area_overlay(root):
    r = create_graph(spec(chart_type="area", series=[dict(dataset="spx_ohlcv", x="date", y="volume", label="V")]))
    doc = load(root)
    assert r.trace_count == 1 and doc["data"][0]["fill"] == "tozeroy" and "stackgroup" not in doc["data"][0]
    assert_no_data(doc)


def test_area_stack_by_group(root):
    create_graph(spec(chart_type="area", area_mode="stack", series=[
        dict(dataset="balances", x="date", y="balance", label="B", group_by="currency", aggregate="sum")]))
    doc = load(root)
    assert len(doc["data"]) == 3 and {t["stackgroup"] for t in doc["data"]} == {"one"}


@pytest.mark.parametrize("kw, match", [
    (dict(chart_type="line", area_mode="stack"), "area_mode is only valid"),
    (dict(chart_type="area", area_mode="stack", series=[dict(dataset="spx_vs_gold", x="date", y="spx_close", label="A", axis="secondary")], y2_title="Y2"), "share one axis"),
    (dict(chart_type="area", series=[dict(dataset="spx_vs_gold", x="date", y="spx_close", label="A", axis="secondary")], y2_title="Y2"), "not supported for area"),
    (dict(chart_type="area", series=[dict(dataset="balances", x="date", y="balance", label="B")]), "repeated values"),
])
def test_area_errors(kw, match):
    with pytest.raises(GraphError, match=match):
        create_graph(spec(**kw))
