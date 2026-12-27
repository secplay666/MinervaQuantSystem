"""Fetch the top-10 float shareholders (十大流通股东) from Eastmoney for the social-security-fund test.

Only the fields we need are kept: stock code, holder name, holder type, report period, announcement date,
holding.  Writes one csv per report period under data2/holders/.

    ../../.venv/Scripts/python.exe fetch_holders_em.py data2/holders 2010-03-31 2026-09-30
"""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
BASE = {
    "sortColumns": "UPDATE_DATE,SECURITY_CODE,HOLDER_RANK", "sortTypes": "-1,1,1", "pageSize": "500",
    "reportName": "RPT_CUSTOM_F10_EH_FREEHOLDERS_JOIN_FREEHOLDER_SHAREANALYSIS",
    "columns": "ALL;D10_ADJCHRATE,D30_ADJCHRATE,D60_ADJCHRATE", "source": "WEB", "client": "WEB",
}
KEEP = ["SECURITY_CODE", "HOLDER_NAME", "HOLDER_TYPE", "END_DATE", "UPDATE_DATE", "HOLD_NUM", "HOLD_RATIO",
        "HOLDNUM_CHANGE_NAME"]


def get_page(date: str, page: int, tries: int = 4) -> list[dict]:
    params = dict(BASE, pageNumber=str(page), filter=f"(END_DATE='{date}')")
    for t in range(tries):
        try:
            r = requests.get(URL, params=params, timeout=40)
            j = r.json()
            res = j.get("result")
            if res is None:
                return []
            return res.get("data") or []
        except Exception:
            time.sleep(1.5 * (t + 1))
    raise RuntimeError(f"failed {date} page {page}")


def fetch_quarter(date: str, out_dir: Path, workers: int = 6) -> int:
    out = out_dir / f"em_{date.replace('-', '')}.csv"
    if out.exists():
        return len(pd.read_csv(out))
    params = dict(BASE, pageNumber="1", filter=f"(END_DATE='{date}')")
    j = requests.get(URL, params=params, timeout=40).json()
    res = j.get("result")
    if not res:
        print(date, "no data", j.get("message"))
        return 0
    pages = int(res["pages"])
    rows: list[dict] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for data in ex.map(lambda p: get_page(date, p), range(1, pages + 1)):
            rows.extend(data)
    df = pd.DataFrame(rows)
    cols = [c for c in KEEP if c in df.columns]
    df = df[cols].drop_duplicates()
    df.to_csv(out, index=False)
    return len(df)


def main() -> None:
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    start, end = pd.Timestamp(sys.argv[2]), pd.Timestamp(sys.argv[3])
    dates = pd.date_range(start, end, freq="QE").strftime("%Y-%m-%d").tolist()
    for d in dates:
        t0 = time.time()
        try:
            n = fetch_quarter(d, out_dir)
            print(f"{d}: {n} rows, {time.time() - t0:.0f}s", flush=True)
        except Exception as e:  # keep going, report at the end
            print(f"{d}: ERROR {e}", flush=True)


if __name__ == "__main__":
    main()
