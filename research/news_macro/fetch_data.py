"""Data for the macro-event backtest (2026-11-29).  Run on the server:

    cd ~/L1/research/news_macro && TQDM_DISABLE=1 nice -n 10 ~/L1/minerva-dev/.venv/bin/python -I fetch_data.py \
        ~/L1/MinervaQuantSystem/data/market.duckdb data

Writes into DATA:
  macro_releases.parquet  AKShare (Jin10) release tables: series, release date (Beijing), actual, forecast, previous
  us_indices.parquet      Sina daily bars: S&P 500, Nasdaq Composite, Dow, Nasdaq 100 (US session dates)
  global_assets.parquet   Sina foreign futures, continuous: COMEX gold, NYMEX crude, COMEX copper; US dollar index
  a_indices.parquet       A-share indices from the production market.duckdb (opened read-only)
  sw_l1.parquet           Shenwan level-1 industry indices, same source
GPR and EPU are downloaded separately into DATA/downloads (see README).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import akshare as ak
import duckdb
import pandas as pd

MACRO = {  # series id: (AKShare function, label)
    "us_cpi_mom": ("macro_usa_cpi_monthly", "美国CPI月率"),
    "us_core_cpi_mom": ("macro_usa_core_cpi_monthly", "美国核心CPI月率"),
    "us_nfp": ("macro_usa_non_farm", "美国非农就业人数"),
    "us_unemployment": ("macro_usa_unemployment_rate", "美国失业率"),
    "us_ism_pmi": ("macro_usa_ism_pmi", "美国ISM制造业PMI"),
    "fomc": ("macro_bank_usa_interest_rate", "美联储利率决议"),
    "cn_cpi_yoy": ("macro_china_cpi_yearly", "中国CPI年率"),
    "cn_ppi_yoy": ("macro_china_ppi_yearly", "中国PPI年率"),
    "cn_pmi": ("macro_china_pmi_yearly", "中国官方制造业PMI"),
    "cn_caixin_pmi": ("macro_china_cx_pmi_yearly", "财新制造业PMI"),
    "cn_exports_yoy": ("macro_china_exports_yoy", "中国出口年率(美元)"),
    "cn_gdp_yoy": ("macro_china_gdp_yearly", "中国GDP年率"),
}
US = {".INX": "标普500", ".IXIC": "纳斯达克综合", ".DJI": "道琼斯", ".NDX": "纳斯达克100"}
ASSETS = {"GC": "COMEX黄金", "CL": "NYMEX原油", "HG": "COMEX铜", "DINIW": "美元指数"}
A = {"sh000300": "沪深300", "sh000016": "上证50", "sh000905": "中证500", "sh000852": "中证1000",
     "sz399006": "创业板指", "sh000688": "科创50"}


def macro(out: Path) -> None:
    frames = []
    for sid, (fn, label) in MACRO.items():
        raw = getattr(ak, fn)()
        frames.append(pd.DataFrame({"series": sid, "label": label, "date": pd.to_datetime(raw["日期"]),
                                    "actual": pd.to_numeric(raw["今值"], errors="coerce"),
                                    "forecast": pd.to_numeric(raw["预测值"], errors="coerce"),
                                    "previous": pd.to_numeric(raw["前值"], errors="coerce")}))
        print(sid, len(raw), raw["日期"].max())
        time.sleep(1)
    pd.concat(frames, ignore_index=True).to_parquet(out / "macro_releases.parquet", index=False)


def us(out: Path) -> None:
    frames = []
    for symbol, name in US.items():
        raw = ak.index_us_stock_sina(symbol=symbol)
        frames.append(pd.DataFrame({"symbol": symbol, "name": name, "trade_date": pd.to_datetime(raw["date"]),
                                    "open": raw["open"], "close": raw["close"]}))
        print(symbol, len(raw), raw["date"].max())
        time.sleep(1)
    pd.concat(frames, ignore_index=True).to_parquet(out / "us_indices.parquet", index=False)


def assets(out: Path) -> None:
    frames = []
    for symbol, name in ASSETS.items():
        try:
            raw = ak.futures_foreign_hist(symbol=symbol)
        except Exception as e:  # noqa: BLE001 - one missing asset is not fatal
            print(symbol, "failed:", type(e).__name__, str(e)[:100])
            continue
        frames.append(pd.DataFrame({"symbol": symbol, "name": name, "trade_date": pd.to_datetime(raw["date"]),
                                    "open": pd.to_numeric(raw["open"], errors="coerce"),
                                    "close": pd.to_numeric(raw["close"], errors="coerce")}))
        print(symbol, len(raw), raw["date"].min(), raw["date"].max())
        time.sleep(1)
    pd.concat(frames, ignore_index=True).to_parquet(out / "global_assets.parquet", index=False)


def a_shares(database: str, out: Path) -> None:
    con = duckdb.connect(database, read_only=True)
    a = con.execute("SELECT symbol, trade_date, open, close FROM index_bars WHERE symbol IN ({}) ORDER BY 1, 2".format(
        ",".join(f"'{s}'" for s in A))).fetchdf()
    a["name"] = a["symbol"].map(A)
    a.to_parquet(out / "a_indices.parquet", index=False)
    sw = con.execute("SELECT symbol, name, trade_date, open, close FROM sw_index_bars ORDER BY 1, 3").fetchdf()
    sw.to_parquet(out / "sw_l1.parquet", index=False)
    print("a", a.groupby("symbol")["trade_date"].agg(["min", "max", "count"]).to_string())
    print("sw", sw["name"].nunique(), sw["trade_date"].min(), sw["trade_date"].max())


def main() -> None:
    database, out = sys.argv[1], Path(sys.argv[2]).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    a_shares(database, out)
    macro(out)
    us(out)
    assets(out)


if __name__ == "__main__":
    main()
