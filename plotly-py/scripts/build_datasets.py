"""Rebuild all CSV datasets in ../../data. Real data: Yahoo Finance + FRED (2026 YTD).

Usage: micromamba run -n py python scripts/build_datasets.py [balances]
Fails loudly (no synthetic fallback) if a source is unavailable. Only `balances` is synthetic (seed 42).
"""
from __future__ import annotations

import io
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

DATA = Path(__file__).resolve().parents[2] / "data"
START = "2026-01-01"
UA = {"User-Agent": "Mozilla/5.0"}


def yahoo(symbol: str) -> pd.DataFrame:
    p1 = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
    p2 = int(datetime.now(timezone.utc).timestamp()) + 86400
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    r = requests.get(url, params={"period1": p1, "period2": p2, "interval": "1d"}, headers=UA, timeout=30)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    # Convert with the exchange tz *name* (DST-aware); a fixed gmtoffset shifts dates after DST changes.
    tz = ZoneInfo(res["meta"]["exchangeTimezoneName"])
    dates = [datetime.fromtimestamp(t, tz=tz).strftime("%Y-%m-%d") for t in res["timestamp"]]
    df = pd.DataFrame({"date": dates, **{k: q[k] for k in ["open", "high", "low", "close", "volume"]}})
    df = df.dropna(subset=["open", "high", "low", "close"]).drop_duplicates("date", keep="last")
    df = df[df["date"] >= START]
    df["volume"] = df["volume"].fillna(0).astype("int64")
    return df.round(4).reset_index(drop=True)


def _get_with_retry(url: str, params: dict[str, str], retries: int = 3) -> requests.Response:
    """GET with retries; re-raises the last network error."""
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=(10, 60))
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == retries - 1:
                raise
    raise RuntimeError("unreachable: retries must be >= 1")


def fred(series: str, col: str) -> pd.DataFrame:
    # FRED stalls on browser-like User-Agents sometimes; use the default one and retry.
    r = _get_with_retry("https://fred.stlouisfed.org/graph/fredgraph.csv", {"id": series, "cosd": START})
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["date", col]
    df[col] = pd.to_numeric(df[col], errors="coerce")  # FRED uses '.' for missing
    return df.dropna().query("date >= @START").reset_index(drop=True)


def balances() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    months = pd.date_range("2025-01-31", periods=12, freq="ME").strftime("%Y-%m-%d")
    # Same order of magnitude on purpose (JPY is "in JPY, scaled") so currencies are visually comparable.
    scale = {"USD": 5.0e8, "EUR": 4.2e8, "JPY": 4.6e8}
    rows = []
    for m in months:
        for market in ["CME", "ICE", "EUREX"]:
            for cur, s in scale.items():
                rows.append((m, market, cur, round(float(s * rng.uniform(0.6, 1.4)), 2)))
    return pd.DataFrame(rows, columns=["date", "market", "currency", "balance"])


META = {
    "spx_ohlcv": {"description": "S&P 500 index, daily OHLCV, 2026 YTD", "source": "Yahoo Finance (^GSPC)"},
    "gold_ohlcv": {"description": "CME gold futures, daily OHLCV, 2026 YTD", "source": "Yahoo Finance (GC=F)"},
    "sofr": {"description": "Secured Overnight Financing Rate (%)", "source": "FRED (SOFR)"},
    "fed_funds": {"description": "Effective federal funds rate (%)", "source": "FRED (EFFR)"},
    "spx_vs_gold": {"description": "S&P 500 and gold futures closes, joined on date", "source": "Yahoo Finance (^GSPC, GC=F), derived"},
    "sofr_vs_fed_funds": {"description": "SOFR and effective fed funds rate, joined on date", "source": "FRED (SOFR, EFFR), derived"},
    "balances": {"description": "Month-end balances by market and currency (2025)", "source": "Synthetic (seed 42)", "synthetic": True},
}


def write_meta(names: list[str]) -> None:
    """Write one metadata file per dataset: data/<name>.json next to data/<name>.csv."""
    import json
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for n in names:
        meta = {"name": n, **META[n], "synthetic": META[n].get("synthetic", False), "fetched_at": today}
        (DATA / f"{n}.json").write_text(json.dumps(meta, indent=2) + "\n")


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    if sys.argv[1:] == ["balances"]:  # offline, synthetic only: no re-download of market data
        df = balances()
        df.to_csv(DATA / "balances.csv", index=False)
        write_meta(["balances"])
        print(f"balances: {len(df)} rows")
        return
    out = {
        "spx_ohlcv": yahoo("^GSPC"),
        "gold_ohlcv": yahoo("GC=F"),
        "sofr": fred("SOFR", "rate"),
        "fed_funds": fred("EFFR", "rate"),
    }
    out["spx_vs_gold"] = (out["spx_ohlcv"][["date", "close"]].rename(columns={"close": "spx_close"})
        .merge(out["gold_ohlcv"][["date", "close"]].rename(columns={"close": "gold_close"}), on="date"))
    out["sofr_vs_fed_funds"] = (out["sofr"].rename(columns={"rate": "sofr"})
        .merge(out["fed_funds"].rename(columns={"rate": "fed_funds"}), on="date"))
    out["balances"] = balances()
    for name, df in out.items():
        if df.empty:
            sys.exit(f"ERROR: dataset {name} is empty")
        df.to_csv(DATA / f"{name}.csv", index=False)
        print(f"{name}: {len(df)} rows, {df['date'].min()} -> {df['date'].max()}")
    write_meta(list(out))


if __name__ == "__main__":
    main()
