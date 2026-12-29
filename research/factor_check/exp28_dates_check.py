"""Experiment 28h (2026-12-29): the fetched holdings files against the live Eastmoney tables.

The fetch (fetch_em_orghold.py) pulled every report date from 2003-03-31 on, date by date, and checked each
date against the vendor's own row count.  This script repeats that check against the live table and accounts
for the rows the live table has in addition to the files (the fetch started at 2003):

  1. row counts of the three files, and the files' own consistency (one 机构汇总 row per stock-date in the
     type file, the same number of rows per report date in the summary file)
  2. per report date: the 机构汇总 rows in the type file vs the live count (exact-date filters only)
  3. the live row count per institution type (all dates)
  4. the rows before 2003-03-31 that the fetch did not pull (live total - file total = 5,211 机构汇总 rows
     and 5,211 基金 rows, none of any other type): the row count of every month-end from 1998-01 to
     2003-02 (exact-date queries; 0 when the vendor has no rows for that date)

No range filter is used: the vendor's range queries on REPORT_DATE were slow enough to hang.

Writes data/exp28_dates_check.json.  Usage: python exp28_dates_check.py
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "exp28_dates_check.json"
URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Referer": "https://data.eastmoney.com/"}
SLEEP = 0.15
TYPES = ("00", "01", "02", "03", "04", "05", "06", "07")


def get(report: str, columns: str, flt: str, page: int = 1, size: int = 1, sort: str = "",
        tries: int = 4) -> dict:
    params = {"reportName": report, "columns": columns, "pageNumber": str(page), "pageSize": str(size),
              "filter": flt}
    if sort:
        params["sortColumns"], params["sortTypes"] = sort, "1"
    last = None
    for attempt in range(tries):
        try:
            j = requests.get(URL, params=params, headers=HEADERS, timeout=45).json()
            if j.get("success") and j.get("result"):
                return j["result"]
            last = j.get("message")
        except Exception as exc:  # noqa: BLE001 - any network / parse failure is retried
            last = repr(exc)
        time.sleep(2 ** attempt)
    raise RuntimeError(f"{report} {flt} page {page}: {last!r}")


def count(report: str, flt: str) -> int:
    """Row count of a filter; 0 when the vendor answers that the filter has no rows."""
    last = None
    for attempt in range(4):
        try:
            j = requests.get(URL, params={"reportName": report, "columns": "SECURITY_CODE", "pageNumber": "1",
                                           "pageSize": "1", "filter": flt}, headers=HEADERS, timeout=45).json()
            if j.get("success") and j.get("result"):
                return int(j["result"]["count"])
            if j.get("message") == "返回数据为空":
                return 0
            last = j.get("message")
        except Exception as exc:  # noqa: BLE001 - any network / parse failure is retried
            last = repr(exc)
        time.sleep(2 ** attempt)
    raise RuntimeError(f"{report} {flt}: {last!r}")


def main() -> None:
    T = pd.read_csv(HERE / "data5" / "em_orghold_type.csv", dtype={"SECUCODE": str}, low_memory=False,
                    usecols=["SECUCODE", "REPORT_DATE", "ORG_TYPE"])
    S = pd.read_csv(HERE / "data5" / "em_orghold_sum.csv", dtype={"SECUCODE": str}, low_memory=False,
                    usecols=["SECUCODE", "REPORT_DATE"])
    MG = pd.read_csv(HERE / "data5" / "em_margin_monthend.csv", dtype={"SECUCODE": str}, low_memory=False,
                     usecols=["SECUCODE", "DATE"])
    dates = sorted(T.REPORT_DATE.unique())
    assert dates == sorted(S.REPORT_DATE.unique()), "the type file and the summary file cover different dates"
    assert T.duplicated(["SECUCODE", "REPORT_DATE", "ORG_TYPE"]).sum() == 0, "duplicate keys in the type file"
    assert S.duplicated(["SECUCODE", "REPORT_DATE"]).sum() == 0, "duplicate keys in the summary file"
    assert MG.duplicated(["SECUCODE", "DATE"]).sum() == 0, "duplicate keys in the margin file"
    by_date_type = T[T.ORG_TYPE == 0].groupby("REPORT_DATE").size()
    by_date_sum = S.groupby("REPORT_DATE").size()
    assert (by_date_type == by_date_sum.reindex(dates)).all(), "a report date has different row counts"

    per_date = []
    for d in dates:
        lt = count("RPT_MAIN_ORGHOLD", f'(REPORT_DATE=\'{d}\')(ORG_TYPE="00")')
        per_date.append({"date": d, "file_type00": int(by_date_type[d]), "live_type00": lt})
        time.sleep(SLEEP)
    PD = pd.DataFrame(per_date)
    mism = PD[PD.file_type00 != PD.live_type00]
    print(f"report dates checked: {len(PD)} ({dates[0]} .. {dates[-1]}); dates whose 机构汇总 row count differs "
          f"from the live table: {len(mism)}")

    live_by_type = {}
    for t in TYPES:
        live_by_type[t] = count("RPT_MAIN_ORGHOLD", f'(ORG_TYPE="{t}")')
        time.sleep(SLEEP)
    file_by_type = {f"{k:02d}": int(v) for k, v in T.ORG_TYPE.value_counts().sort_index().items()}
    extra = {t: live_by_type[t] - file_by_type[t] for t in TYPES}
    print("rows by institution type (file / live / live - file):",
          {t: f"{file_by_type[t]:,} / {live_by_type[t]:,} / {extra[t]:+,}" for t in TYPES})
    assert all(extra[t] == 0 for t in TYPES if t not in ("00", "01")), "an unexpected type differs"

    # the rows the fetch did not pull: 5,211 机构汇总 rows and 5,211 基金 rows, none of any other type.  The
    # fetch started at 2003-03-31, so every month-end before that date is queried one by one (exact dates;
    # the vendor's bounded range filters on REPORT_DATE are slow enough to hang).
    res = get("RPT_MAIN_ORGHOLD", "REPORT_DATE,SECURITY_CODE", '(ORG_TYPE="00")', size=500, sort="REPORT_DATE")
    first_date = min(str(r["REPORT_DATE"])[:10] for r in res["data"])
    month_ends = [str(pd.Period(m, freq="M").end_time.date())
                  for m in pd.period_range("1998-01", "2003-02", freq="M")]
    m_counts = {}
    for d in month_ends:
        if d >= dates[0]:
            continue
        m_counts[d] = count("RPT_MAIN_ORGHOLD", f'(REPORT_DATE=\'{d}\')(ORG_TYPE="00")')
        time.sleep(SLEEP)
    accounted = sum(m_counts.values())
    pre_rows = extra["00"]
    on_dates = {d: v for d, v in m_counts.items() if v > 0}
    print(f"rows not in the file (机构汇总): {pre_rows:,}; on the {len(on_dates)} month-ends before "
          f"{dates[0]} that have rows: {accounted:,}; unaccounted: {pre_rows - accounted:,}; earliest date "
          f"in the live table: {first_date}")
    print("  ", on_dates)
    assert accounted <= pre_rows, "more rows before 2003 than the live-minus-file difference"

    assert len(mism) == 0, "a fetched report date differs from the live table"
    out = {"file_type_rows": int(len(T)), "file_sum_rows": int(len(S)), "file_margin_rows": int(len(MG)),
           "margin_dates": int(MG.DATE.nunique()), "margin_first": str(MG.DATE.min()),
           "margin_last": str(MG.DATE.max()), "report_dates": len(dates), "first_date": dates[0],
           "last_date": dates[-1], "type00_mismatch_dates": int(len(mism)),
           "live_type_rows_by_type": live_by_type, "file_type_rows_by_type": file_by_type,
           "live_minus_file_by_type": extra,
           "pre2003": {"first_date_in_live_table": first_date, "rows_by_month_end": m_counts,
                       "dates_with_rows": len(on_dates), "rows_accounted": accounted,
                       "rows_not_in_file": pre_rows, "rows_unaccounted": pre_rows - accounted}}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
