"""Experiment 21e (2026-12-28): cumulative BH with the processed forms of OperProfRD and DelDRC.

Two ways of counting the family:
  add      63 rows of data/exp21_bh_combined.csv + the 2 processed rows (65 tests) — conservative,
           every specification that was looked at counts once
  replace  the 63 rows with OperProfRD / DelDRC replaced by their processed forms (63 tests) — the
           processed form is the same hypothesis as the raw one, evaluated on the production pipeline

The exploratory OperProfRD_proc_rdonly spec (pool restricted to R&D-disclosing names, 2018-03+) is NOT
counted as a family member; it is reported separately in the doc.

Usage: python exp21_bh_processed.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
PROC = ["OperProfRD_proc", "DelDRC_proc"]
RAW_OF = {"OperProfRD_proc": "OperProfRD", "DelDRC_proc": "DelDRC"}
ROBUST = ["TotalAccruals_CF", "ChAssetTurnover_TA"]


def bh(t) -> pd.Series:
    return pd.Series(false_discovery_control(2 * norm.sf(pd.Series(t).abs().astype(float))),
                     index=pd.Series(t).index)


def main() -> None:
    base = pd.read_csv(HERE / "data" / "exp21_bh_combined.csv")
    S = pd.read_csv(HERE / "data" / "exp21_processed_summary.csv")
    I = pd.read_csv(HERE / "data" / "exp21_processed_ic_summary.csv")
    s = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal").reindex(PROC)
    ic = I[I.period == "full"].set_index("signal").reindex(PROC)
    new = pd.DataFrame({"batch": "exp21_proc", "signal": PROC, "ls": s.ls_mean.to_numpy(),
                        "ls_t": s.ls_t.to_numpy(), "ic": ic.ic_mean.to_numpy(), "ic_t": ic.ic_t.to_numpy()})

    add = pd.concat([base.drop(columns=["bh_q_ls", "bh_q_ic"]), new], ignore_index=True)
    add["bh_q_ls"], add["bh_q_ic"] = bh(add.ls_t), bh(add.ic_t)
    add.to_csv(HERE / "data" / "exp21_bh_processed_add.csv", index=False)

    rep = base.drop(columns=["bh_q_ls", "bh_q_ic"]).copy()
    for proc, raw in RAW_OF.items():
        rep.loc[rep.signal == raw, ["batch", "signal", "ls", "ls_t", "ic", "ic_t"]] = \
            ["exp21_proc", proc] + new.set_index("signal").loc[proc, ["ls", "ls_t", "ic", "ic_t"]].tolist()
    rep["bh_q_ls"], rep["bh_q_ic"] = bh(rep.ls_t), bh(rep.ic_t)
    rep.to_csv(HERE / "data" / "exp21_bh_processed_replace.csv", index=False)

    for label, df in (("add", add), ("replace", rep)):
        osap = df[~df.signal.isin(ROBUST)].copy()
        osap["bh_q_ls"], osap["bh_q_ic"] = bh(osap.ls_t), bh(osap.ic_t)
        osap.to_csv(HERE / f"data" / f"exp21_bh_processed_{label}_osap.csv", index=False)

    # batch of the two processed specs only
    b = new.copy()
    b["bh_q_ls"], b["bh_q_ic"] = bh(b.ls_t), bh(b.ic_t)

    pd.set_option("display.width", 200)
    print("=== the two processed specs: full all_ew LS / IC t, batch-of-2 BH q ===")
    print(b[["signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))
    for label, df in (("add (65 tests)", add), ("replace (63 tests)", rep)):
        print(f"\n=== cumulative BH, {label} — top 14 by LS q ===")
        print(df.sort_values("bh_q_ls").head(14)[["batch", "signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]]
              .round(4).to_string(index=False))
        print(f"--- {label}: rows with LS q < 0.05: {df[df.bh_q_ls < 0.05].signal.tolist()}")
        print(f"--- {label}: rows with IC q < 0.05: {df[df.bh_q_ic < 0.05].signal.tolist()}")
    print("\nwrote data/exp21_bh_processed_{add,replace}.csv (+ _osap)")


if __name__ == "__main__":
    main()
