"""Probe 3 (2026-12-29): type-level institutional holdings table, short interest endpoint, analyst report columns."""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36", "Referer": "https://data.eastmoney.com/"}


def call(report: str, columns: str = "ALL", flt: str = "", page: int = 1, size: int = 5, sort: str = "") -> dict:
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


print("== RPT_MAIN_ORGHOLD full column list (one row)")
j = call("RPT_MAIN_ORGHOLD", "ALL", '(SECUCODE="000001.SZ")(REPORT_DATE=\'2024-03-31\')', size=20)
if j.get("result"):
    print("   columns:", list(j["result"]["data"][0].keys()))
    for r in j["result"]["data"]:
        print("   ", {k: r[k] for k in ("ORG_TYPE", "ORG_TYPE_NAME", "HOULD_NUM", "FREESHARES_RATIO",
                                         "TOTALSHARES_RATIO", "NOTICE_DATE") if k in r})
else:
    print("   NO", j.get("message"))

print("== page size limits (RPT_MAIN_ORGHOLD, 2024-03-31)")
for size in (500, 1000, 5000):
    j = call("RPT_MAIN_ORGHOLD", "SECURITY_CODE", "(REPORT_DATE='2024-03-31')", size=size)
    r = j.get("result") or {}
    print(f"   size {size}: count {r.get('count')} pages {r.get('pages')} rows {len(r.get('data') or [])}")

print("== ORG_TYPE filter + date range filter")
for flt in ('(ORG_TYPE in ("01","02","03","04","05","06"))',
            '(ORG_TYPE in ("01","02","03","04","05","06"))(REPORT_DATE>=\'2003-01-01\')',
            '(ORG_TYPE in ("01","02","03","04","05","06"))(REPORT_DATE>=\'2015-01-01\')(REPORT_DATE<=\'2015-12-31\')'):
    j = call("RPT_MAIN_ORGHOLD", "SECURITY_CODE", flt, size=1)
    r = j.get("result") or {}
    print(f"   {flt} -> count {r.get('count')} {j.get('message') or ''}")

print("== short interest: RPTA_WEB_RZRQ_GGMX")
j = call("RPTA_WEB_RZRQ_GGMX", "ALL", "(DATE='2024-03-29')", size=3)
if j.get("result"):
    print("   count", j["result"]["count"], "columns:", list(j["result"]["data"][0].keys()))
    for r in j["result"]["data"]:
        print("   ", r)
else:
    print("   NO", j.get("message"))
j = call("RPTA_WEB_RZRQ_GGMX", "SCODE,DATE", "(DATE>='2024-03-01')(DATE<='2024-03-31')", size=1)
r = j.get("result") or {}
print("   range filter 2024-03 -> count", r.get("count"), j.get("message") or "")
j = call("RPTA_WEB_RZRQ_GGMX", "SCODE,DATE", "(DATE='2010-04-30')", size=1)
r = j.get("result") or {}
print("   2010-04-30 -> count", r.get("count"), j.get("message") or "")

print("== em_reports columns (analyst forecasts, for RIO_Disp)")
p = Path(__file__).resolve().parents[2] / "research" / "factor_check" / "data5" / "em_reports"
files = sorted(p.glob("*.csv"))
print("   files", len(files), files[0].name, "..", files[-1].name)
d = pd.read_csv(files[-1], nrows=3, dtype=str)
print("   columns:", list(d.columns))
print(d.to_string(index=False)[:1500])
