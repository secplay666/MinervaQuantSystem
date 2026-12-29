"""Probe (2026-12-29): which A-share sources can stand in for 13F institutional ownership.

1. Eastmoney datacenter RPT_F10_EH_FREEHOLDERS  (十大流通股东): one stock, and bulk by report date
2. candidate Eastmoney tables for fund / institution holdings
3. akshare stock_institute_hold (cninfo 机构持股)
"""
from __future__ import annotations

import time
import warnings

import requests

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36", "Referer": "https://data.eastmoney.com/"}


def call(report: str, columns: str, flt: str = "", page: int = 1, size: int = 5, sort: str = "") -> dict:
    p = {"reportName": report, "columns": columns, "pageNumber": str(page), "pageSize": str(size)}
    if flt:
        p["filter"] = flt
    if sort:
        p["sortColumns"], p["sortTypes"] = sort, "1"
    for attempt in range(3):
        try:
            return requests.get(URL, params=p, headers=H, timeout=40).json()
        except Exception as exc:  # noqa: BLE001
            err = repr(exc)
            time.sleep(2)
    return {"success": False, "message": err}


def show(tag: str, j: dict, rows: int = 2) -> None:
    if not j.get("success") or not j.get("result"):
        print(f"== {tag}: NO -> {j.get('message') or j.get('code')}")
        return
    r = j["result"]
    print(f"== {tag}: count {r.get('count')}, pages {r.get('pages')}")
    for d in r.get("data", [])[:rows]:
        print("   ", d)


# 1. top-10 free-float holders
show("FREEHOLDERS 600519.SH", call("RPT_F10_EH_FREEHOLDERS", "ALL", '(SECUCODE="600519.SH")', size=3,
                                   sort="END_DATE"))
show("FREEHOLDERS bulk END_DATE=2024-03-31", call("RPT_F10_EH_FREEHOLDERS", "ALL",
                                                   "(END_DATE='2024-03-31')", size=2))
show("FREEHOLDERS bulk END_DATE=2010-03-31", call("RPT_F10_EH_FREEHOLDERS", "ALL",
                                                   "(END_DATE='2010-03-31')", size=2))
# 2. candidates for fund / institution holdings
for name in ("RPT_MUTUAL_HOLDSTOCKNOR", "RPT_ORG_HOLDSTOCKNOR", "RPT_MUTUAL_HOLD_DET", "RPT_ORG_HOLD_DET",
             "RPT_F10_MAIN_ORGHOLD", "RPT_MAIN_ORGHOLD", "RPT_ORG_SURVEY", "RPT_MUTUAL_HOLDSTOCK",
             "RPT_INST_HOLDSTOCKNOR", "RPT_F10_EH_HOLDERS", "RPT_F10_EH_HOLDERSNUM"):
    show(f"candidate {name}", call(name, "ALL", size=1), rows=1)
    time.sleep(0.4)
# 3. akshare / cninfo
warnings.filterwarnings("ignore")
import akshare as ak  # noqa: E402

try:
    d = ak.stock_institute_hold(symbol="20241")
    print("== ak.stock_institute_hold('20241'):", d.shape, list(d.columns))
    print(d.head(4).to_string(index=False))
except Exception as exc:  # noqa: BLE001
    print("== ak.stock_institute_hold ERR", type(exc).__name__, str(exc)[:200])
