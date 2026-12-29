"""Experiment 28f (2026-12-29): two worked examples for the 13F batch report.

(1) Who is in the institution types, for 600519 (贵州茅台) and 000001 (平安银行) at 2024-06-30: the per-type rows
    of data5/em_orghold_type.csv (local file) and the ten largest shareholders of the same report date from
    Eastmoney's RPT_F10_EH_FREEHOLDERS (live query, top-10 shareholders of the float).  The examples show why
    "其他" and part of "保险" are control / nominee holdings rather than 13F-style institutions.
(2) The per-type rows add up to the 机构汇总 row on every (stock, report date) of the panel symbols: recomputed
    here from the raw file, the same check exp28_osap_13f.py asserts while it runs.

Usage: python exp28_examples.py            (writes data/exp28_examples.json; needs network for part 1)
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "exp28_examples.json"
URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
EXAMPLES = (("600519", "600519.SH", "贵州茅台"), ("000001", "000001.SZ", "平安银行"))
DATE = "2024-06-30"


def top_holders(secucode: str, end_date: str) -> list[dict]:
    q = urllib.parse.urlencode({"reportName": "RPT_F10_EH_FREEHOLDERS", "columns": "ALL", "pageNumber": "1",
                                "pageSize": "10", "client": "WEB", "source": "WEB",
                                "filter": f'(SECUCODE="{secucode}")(END_DATE=\'{end_date}\')',
                                "sortColumns": "HOLDER_RANK", "sortTypes": "1"})
    req = urllib.request.Request(URL + "?" + q, headers={"User-Agent": UA, "Referer": "https://data.eastmoney.com/"})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.loads(r.read().decode("utf-8"))
    res = j.get("result") or {}
    rows = res.get("data") or []
    assert res.get("count") == 10 and len(rows) == 10, f"{secucode} {end_date}: {res.get('count')} rows"
    assert all(str(x["END_DATE"])[:10] == end_date for x in rows)
    return [{"rank": int(x["HOLDER_RANK"]), "name": x["HOLDER_NAME"], "shares": float(x["HOLD_NUM"]),
             "free_pct": float(x["FREE_HOLDNUM_RATIO"])} for x in rows]


def main() -> None:
    symbols = [str(s) for s in np.load(HERE / "data" / "panel.npz", allow_pickle=True)["symbols"]]
    T = pd.read_csv(HERE / "data5" / "em_orghold_type.csv", dtype={"SECUCODE": str}, low_memory=False,
                    usecols=["SECUCODE", "REPORT_DATE", "ORG_TYPE", "ORG_TYPE_NAME", "HOULD_NUM",
                             "TOTALSHARES_RATIO", "FREESHARES_RATIO"])
    T["symbol"] = T.SECUCODE.str[:6]
    T["HOULD_NUM"] = pd.to_numeric(T.HOULD_NUM, errors="coerce")
    T["TOTALSHARES_RATIO"] = pd.to_numeric(T.TOTALSHARES_RATIO, errors="coerce")
    T["FREESHARES_RATIO"] = pd.to_numeric(T.FREESHARES_RATIO, errors="coerce")

    # (2) the per-type rows must add up to the 机构汇总 row on every stock-date of the panel symbols
    P = T[T.symbol.isin(set(symbols))]
    sub = P[P.ORG_TYPE != 0].groupby(["REPORT_DATE", "symbol"], sort=False)[
        ["HOULD_NUM", "TOTALSHARES_RATIO"]].sum()
    tot = P[P.ORG_TYPE == 0].set_index(["REPORT_DATE", "symbol"])[["HOULD_NUM", "TOTALSHARES_RATIO"]]
    assert int(P.ORG_TYPE.nunique()) == 8, sorted(P.ORG_TYPE.unique())
    only_sub = int((~sub.index.isin(tot.index)).sum())
    only_tot = int((~tot.index.isin(sub.index)).sum())
    assert only_sub == 0 and only_tot == 0, f"stock-dates differ: {only_sub} only with types, {only_tot} only total"
    cnt_diff = (sub.HOULD_NUM - tot.HOULD_NUM).abs()
    rat_diff = (sub.TOTALSHARES_RATIO - tot.TOTALSHARES_RATIO).abs()
    same_ratio = float((P.TOTALSHARES_RATIO == P.FREESHARES_RATIO).mean())

    out = {"date": DATE, "type_rows_panel": int(len(P)), "stock_dates_checked": int(len(sub)),
           "count_mismatch": int((cnt_diff > 0).sum()), "ratio_mismatch_over_0p01pp": int((rat_diff > 0.01).sum()),
           "max_ratio_diff_pp": float(rat_diff.max()), "share_rows_total_equals_free_ratio": same_ratio,
           "stocks": {}}
    for sym, secucode, name in EXAMPLES:
        q = T[(T.symbol == sym) & (T.REPORT_DATE == DATE)].sort_values("ORG_TYPE")
        types = [{"type": int(r.ORG_TYPE), "name": r.ORG_TYPE_NAME, "count": int(r.HOULD_NUM),
                  "pct": float(r.TOTALSHARES_RATIO)} for r in q.itertuples()]
        holders = top_holders(secucode, DATE)
        out["stocks"][sym] = {"name": name, "types": types, "top_holders": holders}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"type rows (panel symbols) {out['type_rows_panel']:,}; stock-dates checked {out['stock_dates_checked']:,}; "
          f"count mismatches {out['count_mismatch']}; ratio mismatches > 0.01pp "
          f"{out['ratio_mismatch_over_0p01pp']} (max {out['max_ratio_diff_pp']:.4f}pp); "
          f"rows where TOTALSHARES_RATIO == FREESHARES_RATIO: {same_ratio:.3f}")
    for sym, d in out["stocks"].items():
        print(f"\n== {sym} {d['name']} {DATE}")
        for t in d["types"]:
            print(f"   {t['type']} {t['name']:<6} {t['count']:>6} 家  {t['pct']:8.4f}%")
        print("   top holders of the float:")
        for h in d["top_holders"]:
            print(f"     {h['rank']:>2} {h['name']:<34} {h['free_pct']:7.3f}%")
    print("\nwrote", OUT)


if __name__ == "__main__":
    main()
