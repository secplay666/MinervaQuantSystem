"""Experiment 27b (2026-12-29): which underlyings have exchange-listed options right now (SSE and SZSE), for the
OSAP Options batch.

The server's option tables show what we ingest; this asks the exchanges directly, so that "A-shares have no
single-stock options" rests on today's contract lists rather than on what we happen to have stored.
  * SSE:  ak.option_current_day_sse()            -> every contract listed today, with its underlying
  * SZSE: ak.option_daily_stats_szse(date)       -> per-underlying statistics of a session

Output (not in git): data/exp27_exchange_underlyings.json

Usage: python exp27_exchange_check.py
"""
from __future__ import annotations

import json
import sys
import warnings
from datetime import date, timedelta
from pathlib import Path

import akshare as ak
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "exp27_exchange_underlyings.json"
SSE_URL = "https://www.sse.com.cn/assortment/options/contract/"
SZSE_URL = "http://www.szse.cn/market/product/option/index.html"


def sse_today() -> dict:
    d = ak.option_current_day_sse()
    code = d["合约交易代码"].astype(str)
    und = code.str.extract(r"^(\d{6})")[0]
    names = d["标的券名称及代码"].astype(str)
    rows = (pd.DataFrame({"underlying": und, "name": names})
            .dropna(subset=["underlying"])
            .groupby("underlying")
            .agg(name=("name", "first"), contracts=("name", "size"))
            .reset_index())
    kinds = d["类型"].astype(str).str.strip()
    return {"session": pd.to_datetime(d["开始日期"].max()).strftime("%Y-%m-%d"), "rows": int(len(d)),
            "n_call_contracts": int((kinds == "认购").sum()), "n_put_contracts": int((kinds == "认沽").sum()),
            "underlyings": rows.to_dict("records")}


def szse_recent(max_back: int = 7) -> dict:
    today = date.today()
    for back in range(max_back):
        day = today - timedelta(days=back)
        if day.weekday() >= 5:
            continue
        try:
            d = ak.option_daily_stats_szse(date=day.strftime("%Y%m%d"))
        except Exception:  # noqa: BLE001 - a non-trading day or an unpublished file
            continue
        if d is None or d.empty:
            continue
        rows = (d[["合约标的代码", "合约标的名称", "成交量", "未平仓合约总数"]]
                .rename(columns={"合约标的代码": "underlying", "合约标的名称": "name",
                                 "成交量": "volume", "未平仓合约总数": "open_interest"}))
        rows["underlying"] = rows.underlying.astype(str).str.zfill(6)
        return {"session": str(d["交易日"].iloc[0]), "rows": int(len(d)), "underlyings": rows.to_dict("records")}
    raise RuntimeError(f"no SZSE option statistics in the {max_back} days before {today}")


def main() -> int:
    warnings.filterwarnings("ignore")
    out = {"sse": sse_today(), "szse": szse_recent()}
    allu = sorted({r["underlying"] for k in ("sse", "szse") for r in out[k]["underlyings"]})
    out["all_underlyings"] = allu
    out["n_underlyings"] = len(allu)
    # a stock code starts with 60 (SSE), 00 or 30 (SZSE) or 8/4/9 (BSE); ETF option underlyings start with 5 or 15
    out["n_stock_like_underlyings"] = sum(u[:2] in ("60", "00", "30") or u[0] in "849" for u in allu)
    assert out["n_stock_like_underlyings"] == 0, f"a stock-like option underlying appeared: {allu}"
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for k in ("sse", "szse"):
        print(f"{k.upper()} {out[k]['session']}: " + ", ".join(f"{r['underlying']} {r['name']}" for r in out[k]["underlyings"]))
    print(f"{out['n_underlyings']} underlyings, {out['n_stock_like_underlyings']} of them stock-like")
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
