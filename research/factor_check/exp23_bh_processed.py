"""Experiment 23f (2026-12-28): cumulative BH with the processed form of MomSeason06YrPlus.

Two ways of counting the family:
  add      the 99 rows of data/exp23_bh_combined_add.csv + the processed row (100 tests) — conservative,
           every specification that was looked at counts once
  replace  MomSeason06YrPlus replaced by MomSeason06YrPlus_proc (97 tests, the same count as the raw family) — the processed form is the same
           hypothesis as the raw one, evaluated on the production pipeline

Only MomSeason06YrPlus_proc is counted. MomSeason06YrPlus_proc_strict (strict window) and
MomSeason06YrPlus_A_proc (alignment check) are checks and are not counted in any family. As in
exp21_bh_processed.py / exp23_bh_combined.py, the OSAP-only variants drop the two robustness rows
TotalAccruals_CF and ChAssetTurnover_TA.

Usage: python exp23_bh_processed.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
PROC = "MomSeason06YrPlus_proc"
RAW_OF = "MomSeason06YrPlus"
ROBUST = ["TotalAccruals_CF", "ChAssetTurnover_TA"]


def bh(t) -> pd.Series:
    t = pd.Series(t).astype(float)
    return pd.Series(false_discovery_control(2 * norm.sf(t.abs())), index=t.index)


def main() -> None:
    S = pd.read_csv(HERE / "data" / "exp23_processed_summary.csv")
    I = pd.read_csv(HERE / "data" / "exp23_processed_ic_summary.csv")
    s = S[(S.period == "full") & (S.variant == "all_ew") & (S.signal == PROC)].iloc[0]
    ic = I[(I.period == "full") & (I.signal == PROC)].iloc[0]
    assert s.months == ic.months, "LS and IC rows cover different months"
    new = pd.DataFrame([{"batch": "exp23_proc", "signal": PROC, "ls": s.ls_mean, "ls_t": s.ls_t,
                         "ic": ic.ic_mean, "ic_t": ic.ic_t}])
    p_ls, p_ic = 2 * norm.sf(abs(s.ls_t)), 2 * norm.sf(abs(ic.ic_t))
    print(f"{PROC}: {int(s.months)} months {s['first']}..{s['last']}; LS {s.ls_mean:.3f} (t {s.ls_t:.3f}, "
          f"p {p_ls:.4f}); IC {ic.ic_mean:.3f} (t {ic.ic_t:.3f}, p {p_ic:.4f})")

    for label, src, n_expected in (("add", "exp23_bh_combined_add.csv", 100),
                                   ("replace", "exp23_bh_combined_replace.csv", 97)):
        base = pd.read_csv(HERE / "data" / src).drop(columns=["bh_q_ls", "bh_q_ic"])
        if label == "add":
            full = pd.concat([base, new], ignore_index=True)
        else:
            assert (base.signal == RAW_OF).sum() == 1, f"{RAW_OF} is not in {src} exactly once"
            full = base.copy()
            full.loc[full.signal == RAW_OF, ["batch", "signal", "ls", "ls_t", "ic", "ic_t"]] = \
                ["exp23_proc", PROC, s.ls_mean, s.ls_t, ic.ic_mean, ic.ic_t]
        assert len(full) == n_expected, f"{label}: {len(full)} rows, expected {n_expected}"
        full["bh_q_ls"], full["bh_q_ic"] = bh(full.ls_t), bh(full.ic_t)
        full.to_csv(HERE / "data" / f"exp23_bh_processed_{label}.csv", index=False)
        osap = full[~full.signal.isin(ROBUST)].copy()
        osap["bh_q_ls"], osap["bh_q_ic"] = bh(osap.ls_t), bh(osap.ic_t)
        osap.to_csv(HERE / "data" / f"exp23_bh_processed_{label}_osap.csv", index=False)
        row = full[full.signal == PROC].iloc[0]
        rawrow = full[full.signal == RAW_OF]
        print(f"\n=== cumulative BH, {label} ({len(full)} tests; {len(osap)} OSAP-only) ===")
        print(f"  {PROC}: LS q {row.bh_q_ls:.4f}, IC q {row.bh_q_ic:.4f}")
        if len(rawrow):
            print(f"  {RAW_OF} (raw, still counted): LS q {rawrow.iloc[0].bh_q_ls:.4f}, "
                  f"IC q {rawrow.iloc[0].bh_q_ic:.4f}")
        print(f"  LS q < 0.05: {full[full.bh_q_ls < 0.05].signal.tolist()}")
        print(f"  IC q < 0.05 ({int((full.bh_q_ic < 0.05).sum())}): {full[full.bh_q_ic < 0.05].signal.tolist()}")
        print("  top 8 by LS q:")
        print(full.sort_values("bh_q_ls").head(8)[
            ["batch", "signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))
    print("\nwrote data/exp23_bh_processed_{add,replace}.csv (+ _osap)")


if __name__ == "__main__":
    main()
