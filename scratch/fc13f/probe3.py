"""Probe 4: per-type row counts, request latency, short-interest history depth."""
from __future__ import annotations

import time

import requests

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36", "Referer": "https://data.eastmoney.com/"}


def call(report, columns="ALL", flt="", page=1, size=5, tries=3):
    p = {"reportName": report, "columns": columns, "pageNumber": str(page), "pageSize": str(size)}
    if flt:
        p["filter"] = flt
    for _ in range(tries):
        try:
            return requests.get(URL, params=p, headers=H, timeout=40).json()
        except Exception as exc:  # noqa: BLE001
            err = repr(exc)
            time.sleep(2)
    return {"success": False, "message": err}


print("== RPT_MAIN_ORGHOLD rows per ORG_TYPE (all dates)")
tot = 0
for t in ("00", "01", "02", "03", "04", "05", "06", "07"):
    j = call("RPT_MAIN_ORGHOLD", "SECURITY_CODE", f'(ORG_TYPE="{t}")', size=1)
    c = (j.get("result") or {}).get("count")
    tot += c or 0
    print(f"   type {t}: {c}")
print("   sum", tot)

print("== latency (500-row pages, 6 sequential)")
t0 = time.time()
for pg in range(1, 7):
    j = call("RPT_MAIN_ORGHOLD", "SECURITY_CODE,REPORT_DATE,ORG_TYPE,HOULD_NUM,TOTALSHARES_RATIO",
             "(REPORT_DATE='2024-03-31')", page=pg, size=500)
    n = len(((j.get("result") or {}).get("data") or []))
    print(f"   page {pg}: {n} rows  t={time.time() - t0:.2f}s")

print("== RPT_F10_MAIN_ORGHOLD columns + sample")
j = call("RPT_F10_MAIN_ORGHOLD", "ALL", '(SECUCODE="000001.SZ")(REPORT_DATE=\'2024-03-31\')', size=1)
if j.get("result"):
    print("   columns:", list(j["result"]["data"][0].keys()))
    print("   ", j["result"]["data"][0])
else:
    print("   NO", j.get("message"))
j = call("RPT_F10_MAIN_ORGHOLD", "SECUCODE", "(REPORT_DATE>='2003-01-01')", size=1)
print("   count 2003+:", (j.get("result") or {}).get("count"))

print("== short interest RPTA_WEB_RZRQ_GGMX: rows per year (first month of each year)")
for y in (2010, 2011, 2013, 2015, 2016, 2018, 2020, 2022, 2024, 2025, 2026):
    j = call("RPTA_WEB_RZRQ_GGMX", "SCODE", f"(DATE>='{y}-01-01')(DATE<='{y}-01-31')", size=1)
    c = (j.get("result") or {}).get("count")
    j2 = call("RPTA_WEB_RZRQ_GGMX", "SCODE", f"(DATE>='{y}-01-01')(DATE<='{y}-01-31')(RQYL>0)", size=1)
    c2 = (j2.get("result") or {}).get("count")
    print(f"   {y}-01: rows {c}  with RQYL>0 {c2}")
