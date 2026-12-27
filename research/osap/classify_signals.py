"""Classify the 331 OSAP signals (SignalDoc 2026.10) and list their source papers.

    python research/osap/classify_signals.py research/osap/SignalDoc.csv research/osap/data

Writes to the output directory:
  signals.csv        all 331 signals with source paper, category, predictability, definition, sample, t-stat
  papers.csv         one row per source paper (Authors, Year): journal, number of signals, clear/likely counts
  by_data.csv        Cat.Data x Predictability counts
  by_economic.csv    Cat.Economic counts (with clear/likely)
  by_journal.csv     Journal counts
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

PRED_ORDER = ["clear", "likely", "indirect", "not", "drop"]
PRED_LABEL = {"1_clear": "clear", "2_likely": "likely", "indirect": "indirect", "4_not": "not", "9_drop": "drop"}


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    d = pd.read_csv(src)
    d["pred"] = d["Predictability in OP"].map(PRED_LABEL)

    cols = ["Acronym", "Cat.Signal", "pred", "Signal Rep Quality", "Authors", "Year", "Journal",
            "LongDescription", "Cat.Data", "Cat.Economic", "SampleStartYear", "SampleEndYear",
            "Sign", "Return", "T-Stat", "Stock Weight", "LS Quantile", "Portfolio Period", "Filter",
            "Evidence Summary", "Key Table in OP", "Test in OP", "Detailed Definition",
            "GScholarCites202509"]
    d[cols].sort_values(["Cat.Data", "Acronym"]).to_csv(out / "signals.csv", index=False)

    papers = (d.groupby(["Authors", "Year"], dropna=False)
                .agg(journal=("Journal", lambda s: s.dropna().iloc[0] if s.notna().any() else ""),
                     signals=("Acronym", "size"),
                     clear=("pred", lambda s: (s == "clear").sum()),
                     likely=("pred", lambda s: (s == "likely").sum()),
                     indirect=("pred", lambda s: (s == "indirect").sum()),
                     notpred=("pred", lambda s: (s == "not").sum()),
                     cites=("GScholarCites202509", "sum"),
                     examples=("Acronym", lambda s: ", ".join(sorted(s)[:4])))
                .reset_index().sort_values(["signals", "Authors"], ascending=[False, True]))
    papers.to_csv(out / "papers.csv", index=False)

    by_data = pd.crosstab(d["Cat.Data"], d["pred"]).reindex(columns=[c for c in PRED_ORDER if c in set(d["pred"])]).fillna(0).astype(int)
    by_data["total"] = by_data.sum(axis=1)
    by_data.loc["All"] = by_data.sum()
    by_data.to_csv(out / "by_data.csv")

    by_econ = (d.groupby("Cat.Economic").agg(total=("Acronym", "size"), clear=("pred", lambda s: (s == "clear").sum()),
                                              likely=("pred", lambda s: (s == "likely").sum()))
                 .sort_values("total", ascending=False))
    by_econ.to_csv(out / "by_economic.csv")

    by_journal = d.groupby("Journal").agg(total=("Acronym", "size"), clear=("pred", lambda s: (s == "clear").sum())).sort_values("total", ascending=False)
    by_journal.to_csv(out / "by_journal.csv")

    print(by_data.to_string())
    print()
    print(by_econ.head(25).to_string())
    print()
    print(by_journal.to_string())
    print(f"\nsignals {len(d)}  papers {len(papers)}  journal missing {d['Journal'].isna().sum()}")


if __name__ == "__main__":
    main()
