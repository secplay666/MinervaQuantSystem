"""exp20 combined BH: extend the 36-row combined OSAP list (exp19_bh_combined_proc.csv, raw RS/ChTax
rows replaced by their processed versions) with the 7 exp20 risk / skewness signals, recompute BH q
over all rows for LS t and IC t. Also the OSAP-only list (drop the 2 robustness rows
TotalAccruals_CF and ChAssetTurnover_TA).

Usage: python exp20_bh_combined.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
RAW = ["Beta", "Coskewness", "CoskewACX", "ReturnSkew", "ReturnSkew3F", "IdioVolAHT", "BetaTailRisk"]
ROBUST = ["TotalAccruals_CF", "ChAssetTurnover_TA"]


def bh(t: np.ndarray) -> np.ndarray:
    return false_discovery_control(2 * norm.sf(np.abs(np.asarray(t, float))))


def main() -> None:
    base = pd.read_csv(HERE / "data" / "exp19_bh_combined_proc.csv")
    S = pd.read_csv(HERE / "data" / "exp20_summary.csv")
    I = pd.read_csv(HERE / "data" / "exp20_ic_summary.csv")
    s = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal").reindex(RAW)
    ic = I[I.period == "full"].set_index("signal").reindex(RAW)
    new = pd.DataFrame({"batch": "exp20", "signal": RAW, "ls": s.ls_mean.to_numpy(),
                        "ls_t": s.ls_t.to_numpy(), "ic": ic.ic_mean.to_numpy(), "ic_t": ic.ic_t.to_numpy()})
    full = pd.concat([base.drop(columns=["bh_q_ls", "bh_q_ic"]), new], ignore_index=True)
    full["bh_q_ls"] = bh(full.ls_t)
    full["bh_q_ic"] = bh(full.ic_t)
    full.to_csv(HERE / "data" / "exp20_bh_combined.csv", index=False)
    osap = full[~full.signal.isin(ROBUST)].copy()
    osap["bh_q_ls"] = bh(osap.ls_t)
    osap["bh_q_ic"] = bh(osap.ic_t)
    osap.to_csv(HERE / "data" / "exp20_bh_combined_osap.csv", index=False)
    pd.set_option("display.width", 200)
    print(f"=== combined BH, {len(full)} rows (LS / IC t and q), sorted by bh_q_ls ===")
    print(full.sort_values("bh_q_ls")[["batch", "signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]]
          .round(3).to_string(index=False))
    print(f"\n=== OSAP-only, {len(osap)} rows ===")
    print(osap.sort_values("bh_q_ls")[["batch", "signal", "ls_t", "bh_q_ls", "ic_t", "bh_q_ic"]].head(12)
          .round(3).to_string(index=False))
    print("\nwrote data/exp20_bh_combined.csv, data/exp20_bh_combined_osap.csv")


if __name__ == "__main__":
    main()
