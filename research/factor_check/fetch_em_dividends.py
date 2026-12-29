"""Fetch the full A-share dividend history (2003-2026) from Eastmoney datacenter for the OSAP Event batch (exp26).

Why: the server `dividends` table (data4/dividends.csv) only starts at report_date 2015-12-31, but DivInit /
DivOmit need a clean 24-month payment history and DivSeason needs the payment cycle, so the signal months
would start in 2018. The same vendor endpoint the server ingests (RPT_SHAREBONUS_DET) reaches back to the
1990s; this script pulls report years 2003..2026.

Output: data5/em_dividends.csv
Columns: symbol, report_date, plan_notice_date, notice_date, record_date, ex_date, cash_per_10,
         bonus_per_10, transfer_per_10, progress, plan_profile
(kept raw; the cash amount parsed from plan_profile when PRETAX_BONUS_RMB is null is done in exp26)
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
OUT = HERE / "data5" / "em_dividends.csv"
URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Referer": "https://data.eastmoney.com/"}
FIRST_YEAR, LAST_YEAR = 2003, 2026
PAGE_SIZE = 500
SLEEP = 0.3
RENAME = {"SECURITY_CODE": "symbol", "REPORT_DATE": "report_date", "PLAN_NOTICE_DATE": "plan_notice_date",
          "NOTICE_DATE": "notice_date", "EQUITY_RECORD_DATE": "record_date",
          "EX_DIVIDEND_DATE": "ex_date", "PRETAX_BONUS_RMB": "cash_per_10", "BONUS_RATIO": "bonus_per_10",
          "IT_RATIO": "transfer_per_10", "ASSIGN_PROGRESS": "progress", "IMPL_PLAN_PROFILE": "plan_profile"}
COLUMNS = ",".join(RENAME)


def call(year: int, page: int, tries: int = 5) -> dict:
    params = {"reportName": "RPT_SHAREBONUS_DET", "columns": COLUMNS,
              "filter": f"(REPORT_DATE>='{year}-01-01')(REPORT_DATE<='{year}-12-31')",
              "pageNumber": str(page), "pageSize": str(PAGE_SIZE),
              "sortColumns": "SECURITY_CODE,REPORT_DATE", "sortTypes": "1,1"}
    last = None
    for attempt in range(tries):
        try:
            j = requests.get(URL, params=params, headers=HEADERS, timeout=60).json()
            if j.get("success"):
                return j
            last = j.get("message")
        except Exception as exc:  # noqa: BLE001 - any network / parse failure is retried
            last = exc
        time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"{year} page {page} failed: {last!r}")


def main() -> None:
    t0 = time.time()
    frames = []
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        first = call(year, 1)
        res = first["result"]
        pages, count = int(res["pages"]), int(res["count"])
        rows = list(res["data"])
        time.sleep(SLEEP)
        for page in range(2, pages + 1):
            rows.extend(call(year, page)["result"]["data"])
            time.sleep(SLEEP)
        df = pd.DataFrame(rows).rename(columns=RENAME)[list(RENAME.values())]
        flag = "" if len(df) == count else f"  !! {len(df)} rows for {count} hits"
        print(f"{year} hits {count:5d} pages {pages:3d} rows {len(df):5d}  [{time.time() - t0:5.0f}s]{flag}",
              flush=True)
        frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    out["symbol"] = pd.to_numeric(out["symbol"], errors="coerce")
    out = out.dropna(subset=["symbol"]).astype({"symbol": "int64"})
    key = ["symbol", "report_date", "plan_notice_date", "ex_date", "plan_profile"]
    n0 = len(out)
    out = out.drop_duplicates(subset=key)
    if len(out) != n0:
        print(f"dropped {n0 - len(out)} duplicate rows")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    out.to_csv(tmp, index=False, encoding="utf-8-sig")
    tmp.replace(OUT)
    print(f"wrote {OUT} rows {len(out)}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
