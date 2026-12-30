"""Experiment 29h (2026-12-30): fetch the A-share convertible bond list (Eastmoney, through akshare) and write

  * the raw table to --out-csv (its own new, empty directory: the table is downloaded, i.e. untrusted data), and
  * the facts the inventory needs to --out-json (our own JSON, read by exp29_inventory.py).

This script lives outside that directory, takes every path as an argument and is meant to be run isolated:

Usage: python -I fetch_conv_bonds.py --out-csv <dir>/conv_bonds.csv --out-json <file.json> --panel <panel.npz>
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

JUNK = r"^(?:BBB|BB|B|CCC|CC|C)(?:[+-]|sti)?$"      # SignalDoc: "credit rating of BBB or lower"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-csv", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--panel", required=True)
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    import akshare as ak
    b = ak.bond_zh_cov()

    out = Path(a.out_csv)
    out.parent.mkdir(parents=True, exist_ok=True)
    assert not any(out.parent.iterdir()), f"{out.parent} is not empty"
    b.to_csv(out, index=False, encoding="utf-8")

    p = np.load(a.panel, allow_pickle=True)
    syms = {str(s) for s in p["symbols"]}
    und = b["正股代码"].astype(str)
    issue = pd.to_datetime(b["申购日期"], errors="coerce")
    rating = b["信用评级"].astype(str)
    junk = rating.str.fullmatch(JUNK)
    facts = {
        "fetched_on": date.today().isoformat(),
        "rows": int(len(b)),
        "underlyings": int(und.nunique()),
        "underlyings_in_panel": int(und[und.isin(syms)].nunique()),
        "first_issue_date": str(issue.min().date()),
        "last_issue_date": str(issue.max().date()),
        "issue_date_missing": int(issue.isna().sum()),
        "issues_by_year": {str(int(y)): int(n) for y, n in issue.dt.year.value_counts().sort_index().items()},
        "listing_date_missing": int(pd.to_datetime(b["上市时间"], errors="coerce").isna().sum()),
        "rating_missing": int(b["信用评级"].isna().sum()),
        "rating_bbb_or_lower": int(junk.sum()),
        "rating_bbb_or_lower_detail": {str(k): int(v) for k, v in rating[junk].value_counts().items()},
        "columns": [str(c) for c in b.columns],
    }
    assert facts["rows"] == len(b) and facts["issue_date_missing"] == 0
    Path(a.out_json).write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", out, f"({facts['rows']} rows)")
    for k, v in facts.items():
        if k != "columns":
            print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
