"""Fetch the Eastmoney stock research-report list (个股研报, qType=0) for the whole A-share market, month by
month, with one checkpoint file per month, for the OSAP analyst batch (exp24).

Why this source: the server database has no analyst data (earnings_forecast is 业绩预告/快报, the company's
own guidance), and the 18 OSAP analyst signals are all built on IBES consensus fields (meanest, stdev_est,
numest, ireccd, fgr5yr, fy0a). The Eastmoney report list carries, per report: the broker, the publish date,
the rating (买入/增持/中性/减持/卖出) and the EPS forecast for this year / next year / two years out, which is
enough to rebuild a monthly consensus.

History: the list starts in 2017-01 (2016 and earlier return 0 hits), about 300-1,600 reports per month.

Fields kept (raw, as returned): infoCode, stockCode, stockName, orgSName, orgName, publishDate,
emRatingName, emRatingValue, lastEmRatingName, lastEmRatingValue, ratingChange, predictThisYearEps,
predictNextYearEps, predictNextTwoYearEps, predictLastYearEps, predictThisYearPe, indvAimPriceL,
indvAimPriceT, reportType, researcher, industryName.

Polite by design: one request every SLEEP seconds, exponential backoff on failure, a month is only written
once all of its pages are in. Re-running skips the months already on disk.

Usage: python fetch_em_reports.py [start_month] [end_month]      (default 2017-01 .. 2026-12)
"""
from __future__ import annotations

import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "data5" / "em_reports"
URL = "https://reportapi.eastmoney.com/report/list"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
SLEEP = 0.5
PAGE_SIZE = 100
FIELDS = ["infoCode", "stockCode", "stockName", "orgSName", "orgName", "publishDate", "emRatingName",
          "emRatingValue", "lastEmRatingName", "lastEmRatingValue", "ratingChange", "predictThisYearEps",
          "predictNextYearEps", "predictNextTwoYearEps", "predictLastYearEps", "predictThisYearPe",
          "indvAimPriceL", "indvAimPriceT", "reportType", "researcher", "industryName"]


def call(begin: str, end: str, page: int, tries: int = 6) -> dict:
    q = {"cb": "", "industryCode": "*", "industry": "*", "rating": "*", "ratingChange": "*",
         "beginTime": begin, "endTime": end, "pageSize": str(PAGE_SIZE), "pageNo": str(page),
         "pageNum": str(page), "pageNumber": str(page), "fields": "", "qType": "0", "orgCode": "",
         "code": "", "rcode": "", "p": "1", "_": str(int(time.time() * 1000))}
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(q), headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8", "replace")
            return json.loads(text[text.index("{"):text.rindex("}") + 1])
        except Exception as exc:  # noqa: BLE001 - any network / parse failure is retried
            last = exc
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"failed {begin}..{end} page {page}: {last!r}")


def main() -> None:
    start = sys.argv[1] if len(sys.argv) > 1 else "2017-01"
    end = sys.argv[2] if len(sys.argv) > 2 else "2026-12"
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for m in pd.period_range(start, end, freq="M"):
        target = OUT / f"{m}.csv"
        if target.exists():
            continue
        begin, last = f"{m}-01", str(m.end_time.date())
        j = call(begin, last, 1)
        hits = int(j.get("hits") or 0)
        pages = max(int(j.get("TotalPage") or 0), math.ceil(hits / PAGE_SIZE))
        rows = list(j.get("data") or [])
        time.sleep(SLEEP)
        for page in range(2, pages + 1):
            rows.extend(call(begin, last, page).get("data") or [])
            time.sleep(SLEEP)
        df = pd.DataFrame([{k: r.get(k) for k in FIELDS} for r in rows])
        if "infoCode" in df.columns:
            df = df.drop_duplicates("infoCode")
        tmp = target.with_suffix(".tmp")
        df.to_csv(tmp, index=False, encoding="utf-8-sig")
        tmp.replace(target)
        flag = "" if len(df) == hits else f"  !! {len(df)} rows for {hits} hits"
        print(f"{m} hits {hits} pages {pages} rows {len(df)}  [{time.time() - t0:6.0f}s]{flag}", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
