"""Experiment 22b (2026-12-28): cumulative BH with the 10 exp22 trading signals.

Two cumulative families, both extending the lists written by exp21_bh_processed.py:
  add      data/exp21_bh_processed_add.csv      (65 tests: raw + processed rows both counted) + 10 = 75
  replace  data/exp21_bh_processed_replace.csv  (63 tests: processed rows replace the raw ones) + 10 = 73

The two non-family extras of exp22 (ShareVol_cont, zerotrade6M_susp) are not counted. As in
exp21_bh_processed.py, the OSAP-only variants drop the two robustness rows TotalAccruals_CF and
ChAssetTurnover_TA.

Usage: python exp22_bh_combined.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
RAW = ["DolVol", "Illiquidity", "ShareVol", "std_turn", "VolSD", "zerotrade1M", "zerotrade6M",
       "zerotrade12M", "VolMkt", "VolumeTrend"]
ROBUST = ["TotalAccruals_CF", "ChAssetTurnover_TA"]


def bh(t) -> pd.Series:
    t = pd.Series(t).astype(float)
    return pd.Series(false_discovery_control(2 * norm.sf(t.abs())), index=t.index)


def main() -> None:
    S = pd.read_csv(HERE / "data" / "exp22_summary.csv")
    I = pd.read_csv(HERE / "data" / "exp22_ic_summary.csv")
    s = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal").reindex(RAW)
    ic = I[I.period == "full"].set_index("signal").reindex(RAW)
    new = pd.DataFrame({"batch": "exp22", "signal": RAW, "ls": s.ls_mean.to_numpy(),
                        "ls_t": s.ls_t.to_numpy(), "ic": ic.ic_mean.to_numpy(), "ic_t": ic.ic_t.to_numpy()})

    b = new.copy()
    b["bh_q_ls"], b["bh_q_ic"] = bh(b.ls_t), bh(b.ic_t)
    new_plain = new.copy()      # the 10 rows without q values, for the cumulative concat

    pd.set_option("display.width", 200)
    print("=== exp22: full all_ew LS / IC t, batch-of-10 BH q ===")
    print(b[["signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))

    for label, src in (("add", "exp21_bh_processed_add.csv"), ("replace", "exp21_bh_processed_replace.csv")):
        base = pd.read_csv(HERE / "data" / src)
        base = base.drop(columns=[c for c in ("bh_q_ls", "bh_q_ic") if c in base.columns])
        full = pd.concat([base, new_plain], ignore_index=True)
        full["bh_q_ls"], full["bh_q_ic"] = bh(full.ls_t), bh(full.ic_t)
        full.to_csv(HERE / "data" / f"exp22_bh_combined_{label}.csv", index=False)
        osap = full[~full.signal.isin(ROBUST)].copy()
        osap["bh_q_ls"], osap["bh_q_ic"] = bh(osap.ls_t), bh(osap.ic_t)
        osap.to_csv(HERE / "data" / f"exp22_bh_combined_{label}_osap.csv", index=False)
        print(f"\n=== cumulative BH, {label} ({len(full)} tests) — top 16 by LS q ===")
        print(full.sort_values("bh_q_ls").head(16)[
            ["batch", "signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))
        print(f"--- {label}: LS q < 0.05: {full[full.bh_q_ls < 0.05].signal.tolist()}")
        print(f"--- {label}: IC q < 0.05: {full[full.bh_q_ic < 0.05].signal.tolist()}")
        print(f"--- {label}: exp22 rows, LS q: "
              + ", ".join(f"{r.signal} {r.bh_q_ls:.4f}" for r in full[full.batch == 'exp22'].itertuples()))
    print("\nwrote data/exp22_bh_combined_{add,replace}.csv (+ _osap)")


if __name__ == "__main__":
    main()
