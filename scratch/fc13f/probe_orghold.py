"""Probe 2 (2026-12-29): depth and meaning of the Eastmoney institutional-holding tables."""
from __future__ import annotations

import time

import requests

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36", "Referer": "https://data.eastmoney.com/"}


def call(report: str, columns: str = "ALL", flt: str = "", page: int = 1, size: int = 500, sort: str = "") -> dict:
    p = {"reportName": report, "columns": columns, "pageNumber": str(page), "pageSize": str(size)}
    if flt:
        p["filter"] = flt
    if sort:
        p["sortColumns"], p["sortTypes"] = sort, "1"
    for _ in range(3):
        try:
            return requests.get(URL, params=p, headers=H, timeout=40).json()
        except Exception as exc:  # noqa: BLE001
            err = repr(exc)
            time.sleep(2)
    return {"success": False, "message": err}


def count(report: str, flt: str) -> int | None:
    j = call(report, "SECURITY_CODE", flt, size=1)
    return j["result"]["count"] if j.get("success") and j.get("result") else None


print("== RPT_F10_MAIN_ORGHOLD: stocks per report date")
for d in ("2003-12-31", "2005-12-31", "2008-12-31", "2010-03-31", "2012-12-31", "2013-12-31", "2014-12-31",
          "2016-03-31", "2018-03-31", "2020-03-31", "2022-03-31", "2024-03-31", "2025-03-31", "2026-09-30"):
    print(f"   {d}: {count('RPT_F10_MAIN_ORGHOLD', f'(REPORT_DATE=\'{d}\')')}")
    time.sleep(0.3)

print("== RPT_MAIN_ORGHOLD: rows per report date (by ORG_TYPE)")
for d in ("1998-06-30", "2003-12-31", "2005-12-31", "2008-12-31", "2010-03-31", "2013-12-31", "2016-03-31",
          "2020-03-31", "2024-03-31", "2026-09-30"):
    print(f"   {d}: {count('RPT_MAIN_ORGHOLD', f'(REPORT_DATE=\'{d}\')')}")
    time.sleep(0.3)

print("== RPT_MAIN_ORGHOLD: ORG_TYPE values on 2024-03-31")
j = call("RPT_MAIN_ORGHOLD", "ORG_TYPE,ORG_TYPE_NAME,HOULD_NUM,HOLD_VALUE,FREESHARES_RATIO,TOTALSHARES_RATIO",
         "(REPORT_DATE='2024-03-31')", size=600, sort="SECURITY_CODE")
rows = j["result"]["data"] if j.get("result") else []
seen = {}
for r in rows:
    k = (r["ORG_TYPE"], r["ORG_TYPE_NAME"])
    seen.setdefault(k, []).append(r)
for k, v in sorted(seen.items()):
    print("   ", k, "rows in first page", len(v), "example", v[0])

print("== RPT_F10_MAIN_ORGHOLD: one stock's full history (000001.SZ), newest first")
j = call("RPT_F10_MAIN_ORGHOLD", "REPORT_DATE,NOTICE_DATE,TOTAL_ORG_NUM,TOTAL_ORG_NUM_CHANGE,TOTAL_SHARES_RATIO,"
         "CHANGE_RATIO,IS_COMPLETE,LABEL_NAME,TOTAL_FREE_SHARES,TOTAL_MARKET_CAP,CLOSE",
         '(SECUCODE="000001.SZ")', size=100, sort="REPORT_DATE")
rows = j["result"]["data"] if j.get("result") else []
print("   rows", len(rows))
for r in rows[:6] + rows[-4:]:
    print("   ", r)

print("== RPT_MAIN_ORGHOLD: one stock's history by type (000001.SZ)")
j = call("RPT_MAIN_ORGHOLD", "REPORT_DATE,ORG_TYPE_NAME,HOULD_NUM,HOLD_VALUE,FREESHARES_RATIO,TOTALSHARES_RATIO",
         '(SECUCODE="000001.SZ")', size=200, sort="REPORT_DATE")
rows = j["result"]["data"] if j.get("result") else []
print("   rows", len(rows))
for r in rows[:12] + rows[-6:]:
    print("   ", r)
