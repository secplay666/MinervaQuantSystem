"""Backfill Eastmoney's block trade details (大宗交易, datacenter RPT_DATA_BLOCKTRADE) into the research area.

One file per month in ~/L1/research/blocktrade/months/, then all A-share rows in blocktrade.parquet.
Resumable: months already saved are skipped (the current month is always fetched again).
Usage: python fetch_blocktrade.py [first_year]
"""
import os
import sys
import time
from datetime import date

import pandas as pd

from quant_system.data_platform.providers.eastmoney_dc import collect_pages, dc_page

OUT = os.path.expanduser("~/L1/research/blocktrade")
MONTHS = f"{OUT}/months"
os.makedirs(MONTHS, exist_ok=True)
REPORT, SORT = "RPT_DATA_BLOCKTRADE", "TRADE_DATE,SECUCODE,DAILY_RANK,DEAL_VOLUME,BUYER_CODE,SELLER_CODE"
first_year = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
today = date.today()
months = [(y, m) for y in range(first_year, today.year + 1) for m in range(1, 13) if (y, m) <= (today.year, today.month)]
for y, m in months:
    path = f"{MONTHS}/{y}-{m:02d}.parquet"
    current = (y, m) == (today.year, today.month)
    if os.path.exists(path) and not current:
        continue
    nxt = f"{y + (m == 12)}-{m % 12 + 1:02d}-01"
    flt = f"(TRADE_DATE>='{y}-{m:02d}-01')(TRADE_DATE<'{nxt}')"
    for attempt in range(5):
        try:
            frame = collect_pages(dc_page, REPORT, flt, SORT, workers=3)
            break
        except Exception as exc:  # network hiccups and pages shifting while fetching
            print(f"{y}-{m:02d} attempt {attempt + 1}: {type(exc).__name__}: {exc}", flush=True)
            time.sleep(10 * (attempt + 1))
    else:
        print(f"{y}-{m:02d} FAILED, rerun later", flush=True)
        continue
    frame.to_parquet(path)
    print(f"{y}-{m:02d}: {len(frame)} rows", flush=True)
    time.sleep(0.5)

parts = [pd.read_parquet(f"{MONTHS}/{f}") for f in sorted(os.listdir(MONTHS)) if f.endswith(".parquet")]
allrows = pd.concat([p for p in parts if not p.empty], ignore_index=True)
allrows["TRADE_DATE"] = pd.to_datetime(allrows["TRADE_DATE"])
a = allrows[allrows["SECURITY_TYPE"].eq("EQA")].copy()
a.to_parquet(f"{OUT}/blocktrade.parquet")
print(f"done: {len(allrows)} rows, A shares {len(a)}, {a['SECURITY_CODE'].nunique()} stocks, "
      f"{a['TRADE_DATE'].min().date()}..{a['TRADE_DATE'].max().date()}; types {allrows['SECURITY_TYPE'].value_counts().to_dict()}",
      flush=True)
