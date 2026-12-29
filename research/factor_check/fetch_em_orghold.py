"""Fetch A-share institutional holdings (机构持股) and month-end securities-lending balances from the Eastmoney
datacenter for the OSAP 13F batch (exp28). The server database has no institutional-holding table.

Three vendor tables, each pulled date by date (report dates are quarter ends) and checkpointed, so a rerun
resumes where it stopped:

  sum     RPT_F10_MAIN_ORGHOLD   one row per (stock, report date): TOTAL_ORG_NUM, TOTAL_SHARES_RATIO,
                                 TOTAL_ORG_NUM_CHANGE, NOTICE_DATE (the disclosure date = point-in-time key)
          -> data5/em_orghold_sum.csv
  type    RPT_MAIN_ORGHOLD       one row per (stock, report date, institution type): HOULD_NUM (家数),
                                 TOTAL_SHARES, FREESHARES_RATIO, TOTALSHARES_RATIO
          -> data5/em_orghold_type.csv
  margin  RPTA_WEB_RZRQ_GGMX     securities-lending balance (融券余量 RQYL, 融券余额 RQYE) per stock on the
                                 second-to-last trading day of every month of the trading calendar from 2013-01 on (2013-01 ..
                                 2026-12; the panel ends 2026-11, so the last date is unused); the exchanges
                                 publish the day's figures after the close, so the previous session is the
                                 last one certainly known at month-end
          -> data5/em_margin_monthend.csv

Output columns are kept as the vendor names them (upper case), except that dates are written as YYYY-MM-DD.
The trading days come from data/panel.npz (sessions), which only covers stocks that were ever in the panel
grid; the vendor rows are not filtered by that.

Usage: python fetch_em_orghold.py
"""
from __future__ import annotations

import json
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
RAW = HERE / "data5" / "fc13f_raw"
LOG = HERE / "data5" / "fc13f_fetch.log"
URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Referer": "https://data.eastmoney.com/"}
PAGE_SIZE = 500
SLEEP = 0.25            # seconds between two requests of one worker
WORKERS = 3
FIRST_REPORT_YEAR = 2003
MARGIN_FIRST_MONTH = "2013-01"
MARGIN_COLUMNS = "SCODE,SECUCODE,SECNAME,DATE,RQYL,RQYE,RZYE,SZ,SPJ,TRADE_MARKET"

_tls = threading.local()
_print_lock = threading.Lock()


def session() -> requests.Session:
    if not hasattr(_tls, "s"):
        s = requests.Session()
        s.headers.update(HEADERS)
        _tls.s = s
    return _tls.s


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    with _print_lock:
        print(line, flush=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def call(report: str, flt: str, page: int, sort: str, columns: str = "ALL", tries: int = 6) -> dict:
    params = {"reportName": report, "columns": columns, "filter": flt, "pageNumber": str(page),
              "pageSize": str(PAGE_SIZE), "sortColumns": sort,
              "sortTypes": ",".join(["1"] * len(sort.split(",")))}
    last = None
    for attempt in range(tries):
        try:
            j = session().get(URL, params=params, timeout=60).json()
            if j.get("success") and j.get("result"):
                return j
            last = j.get("message")
        except Exception as exc:  # noqa: BLE001 - any network / parse failure is retried
            last = repr(exc)
        time.sleep(min(2 ** (attempt + 1), 30))
    raise RuntimeError(f"{report} {flt} page {page} failed: {last!r}")


def fetch_task(task: tuple[str, str, str, str, str]) -> tuple[str, str, int]:
    """(table, report, date, filter, sort) -> checkpoint file with every row of that date."""
    table, report, date, flt, sort = task
    RAW.mkdir(parents=True, exist_ok=True)
    out = RAW / f"{table}_{date}.csv"
    meta = RAW / f"{table}_{date}.json"
    if out.exists() and meta.exists():
        return table, date, -1
    first = call(report, flt, 1, sort, MARGIN_COLUMNS if table == "margin" else "ALL")
    res = first["result"]
    pages, count = int(res["pages"]), int(res["count"])
    rows = list(res["data"])
    time.sleep(SLEEP)
    for page in range(2, pages + 1):
        rows.extend(call(report, flt, page, sort, MARGIN_COLUMNS if table == "margin" else "ALL")["result"]["data"])
        time.sleep(SLEEP)
    df = pd.DataFrame(rows)
    for c in df.columns:
        if c.endswith("_DATE") or c == "DATE":
            df[c] = df[c].astype(str).str[:10]
    tmp = out.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(out)
    meta.write_text(json.dumps({"count": count, "pages": pages, "rows": len(df)}, ensure_ascii=False),
                    encoding="utf-8")
    return table, date, count


def quarter_ends(first_year: int, last: pd.Timestamp) -> list[str]:
    q = pd.date_range(f"{first_year}-03-31", last, freq="QE")
    return [d.strftime("%Y-%m-%d") for d in q]


def margin_dates() -> list[str]:
    panel = np.load(HERE / "data" / "panel.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    months = np.array([s[:7] for s in sessions])
    out = []
    for m in pd.unique(months):
        if m < MARGIN_FIRST_MONTH:
            continue
        s = sessions[months == m]
        out.append(str(s[-2]))            # second-to-last session of the month
    return out


def main() -> None:
    t0 = time.time()
    RAW.mkdir(parents=True, exist_ok=True)
    last_q = pd.Timestamp.today().normalize().to_period("Q").start_time - pd.Timedelta(days=1)
    tasks = []
    for d in quarter_ends(FIRST_REPORT_YEAR, last_q):
        tasks.append(("sum", "RPT_F10_MAIN_ORGHOLD", d, f"(REPORT_DATE='{d}')", "SECURITY_CODE"))
        tasks.append(("type", "RPT_MAIN_ORGHOLD", d, f"(REPORT_DATE='{d}')", "SECURITY_CODE,ORG_TYPE"))
    for d in margin_dates():
        tasks.append(("margin", "RPTA_WEB_RZRQ_GGMX", d, f"(DATE='{d}')", "SCODE"))
    log(f"tasks {len(tasks)} (sum {sum(t[0] == 'sum' for t in tasks)}, type {sum(t[0] == 'type' for t in tasks)}, "
        f"margin {sum(t[0] == 'margin' for t in tasks)}), last quarter {last_q.date()}")
    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for table, date, count in ex.map(fetch_task, tasks):
            done += 1
            if count >= 0:
                log(f"{table:<6} {date} rows {count:6d}  ({done}/{len(tasks)}, {time.time() - t0:5.0f}s)")

    # merge, verifying every date against the vendor's own row count
    problems = []
    for table, name in (("sum", "em_orghold_sum.csv"), ("type", "em_orghold_type.csv"),
                        ("margin", "em_margin_monthend.csv")):
        frames, expected = [], 0
        for f in sorted(RAW.glob(f"{table}_*.csv")):
            m = json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
            expected += m["count"]
            frames.append(pd.read_csv(f, dtype={"SECURITY_CODE": str, "SECUCODE": str, "SCODE": str}))
        df = pd.concat(frames, ignore_index=True)
        key = {"sum": ["SECUCODE", "REPORT_DATE"], "type": ["SECUCODE", "REPORT_DATE", "ORG_TYPE"],
               "margin": ["SECUCODE", "DATE"]}[table]
        dup = int(df.duplicated(key).sum())
        if len(df) != expected or dup:
            problems.append(f"{table}: {len(df)} rows for {expected} expected, {dup} duplicate keys")
        df.to_csv(HERE / "data5" / name, index=False)
        log(f"merged {name}: {len(df)} rows, {len(frames)} dates, duplicates {dup}")
    log(f"done in {time.time() - t0:.0f}s" + ("" if not problems else "  PROBLEMS: " + "; ".join(problems)))
    if not problems:
        shutil.rmtree(RAW)
        log("removed the per-date checkpoints")


if __name__ == "__main__":
    main()
