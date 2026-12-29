"""Fetch company founding dates (成立日期) from Eastmoney datacenter for the OSAP Event batch (exp26).

Source: RPT_F10_BASIC_ORGINFO (same datacenter the financial statements come from). One bulk, paginated
query over A-share securities; a static company attribute, so there is no point-in-time issue.

Output: data5/company_profile.csv
Columns: symbol, secu_code, name, found_date, listing_date, security_type_code
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
OUT = HERE / "data5" / "company_profile.csv"
URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Referer": "https://data.eastmoney.com/"}
FILTER = '(SECURITY_TYPE_CODE in ("058001001","058001008"))'
COLUMNS = "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,FOUND_DATE,LISTING_DATE,SECURITY_TYPE_CODE"
PAGE_SIZE = 500
SLEEP = 0.5


def call(page: int, tries: int = 5) -> dict:
    params = {"reportName": "RPT_F10_BASIC_ORGINFO", "columns": COLUMNS, "filter": FILTER,
              "pageNumber": str(page), "pageSize": str(PAGE_SIZE)}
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
    raise RuntimeError(f"page {page} failed: {last!r}")


def main() -> None:
    first = call(1)
    res = first["result"]
    pages, count = int(res["pages"]), int(res["count"])
    rows = list(res["data"])
    print(f"hits {count} pages {pages}", flush=True)
    for page in range(2, pages + 1):
        time.sleep(SLEEP)
        rows.extend(call(page)["result"]["data"])
        print(f"page {page}/{pages} rows {len(rows)}", flush=True)
    df = pd.DataFrame(rows).rename(columns={
        "SECURITY_CODE": "symbol", "SECUCODE": "secu_code", "SECURITY_NAME_ABBR": "name",
        "FOUND_DATE": "found_date", "LISTING_DATE": "listing_date",
        "SECURITY_TYPE_CODE": "security_type_code"})
    df = df[["symbol", "secu_code", "name", "found_date", "listing_date", "security_type_code"]]
    df["symbol"] = pd.to_numeric(df["symbol"], errors="coerce")
    df = df.dropna(subset=["symbol"]).astype({"symbol": "int64"})
    df = df.drop_duplicates("symbol")
    if len(df) != count:
        print(f"!! {len(df)} unique symbols for {count} hits")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8-sig")
    tmp.replace(OUT)
    print(f"wrote {OUT} rows {len(df)} found_date non-null {df.found_date.notna().sum()}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
