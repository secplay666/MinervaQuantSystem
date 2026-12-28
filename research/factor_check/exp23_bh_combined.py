"""Experiment 23d (2026-12-28): cumulative BH with the exp23 price signals.

Two cumulative families, both extending the lists written by exp22_bh_combined.py:
  add      data/exp22_bh_combined_add.csv      (75 tests) + 24 = 99
  replace  data/exp22_bh_combined_replace.csv  (73 tests) + 24 = 97

The 24 are the exp23 OSAP family signals counted by exp23_eval.py (the 27 family signals minus
NOT_COUNTED: MomSeason16YrPlus, MomOffSeason16YrPlus, MomRev). The checks (<seasonal>_A, MomRev_noov,
AnnouncementReturn_shift, AnnouncementReturn_zero) are not counted. As in exp21_bh_processed.py /
exp22_bh_combined.py, the OSAP-only variants drop the two robustness rows TotalAccruals_CF and
ChAssetTurnover_TA.

Usage: python exp23_bh_combined.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
FAMILY = ["MomSeasonShort", "MomSeason", "MomSeason06YrPlus", "MomSeason11YrPlus", "MomSeason16YrPlus",
          "Mom12mOffSeason", "MomOffSeason", "MomOffSeason06YrPlus", "MomOffSeason11YrPlus",
          "MomOffSeason16YrPlus", "Mom12m", "Mom6m", "MRreversal", "MomVol", "MomRev", "FirmAgeMom",
          "STreversal", "High52", "MaxRet", "RealizedVol", "IdioVol3F", "BetaFP", "PriceDelaySlope",
          "PriceDelayTstat", "Price", "Size", "AnnouncementReturn"]
NOT_COUNTED = {"MomSeason16YrPlus", "MomOffSeason16YrPlus", "MomRev"}
ROBUST = ["TotalAccruals_CF", "ChAssetTurnover_TA"]


def bh(t) -> pd.Series:
    t = pd.Series(t).astype(float)
    return pd.Series(false_discovery_control(2 * norm.sf(t.abs())), index=t.index)


def main() -> None:
    expected = [s for s in FAMILY if s not in NOT_COUNTED]
    L = pd.read_csv(HERE / "data" / "exp23_bh_ls.csv").set_index("signal")
    C = pd.read_csv(HERE / "data" / "exp23_bh_ic.csv").set_index("signal")
    assert sorted(L.index) == sorted(expected), f"exp23_bh_ls.csv is not the counted family: {sorted(L.index)}"
    assert sorted(C.index) == sorted(expected), f"exp23_bh_ic.csv is not the counted family: {sorted(C.index)}"
    L, C = L.reindex(expected), C.reindex(expected)
    new = pd.DataFrame({"batch": "exp23", "signal": expected, "ls": L.ls.to_numpy(),
                        "ls_t": L.ls_t.to_numpy(), "ic": C.ic.to_numpy(), "ic_t": C.ic_t.to_numpy()})

    b = new.copy()
    b["bh_q_ls"], b["bh_q_ic"] = bh(b.ls_t), bh(b.ic_t)
    new_plain = new.copy()      # the rows without q values, for the cumulative concat

    pd.set_option("display.width", 200)
    print(f"=== exp23: full all_ew LS / IC t, batch-of-{len(expected)} BH q ===")
    print(b[["signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))

    for label, src in (("add", "exp22_bh_combined_add.csv"), ("replace", "exp22_bh_combined_replace.csv")):
        base = pd.read_csv(HERE / "data" / src)
        base = base.drop(columns=[c for c in ("bh_q_ls", "bh_q_ic") if c in base.columns])
        full = pd.concat([base, new_plain], ignore_index=True)
        full["bh_q_ls"], full["bh_q_ic"] = bh(full.ls_t), bh(full.ic_t)
        full.to_csv(HERE / "data" / f"exp23_bh_combined_{label}.csv", index=False)
        osap = full[~full.signal.isin(ROBUST)].copy()
        osap["bh_q_ls"], osap["bh_q_ic"] = bh(osap.ls_t), bh(osap.ic_t)
        osap.to_csv(HERE / "data" / f"exp23_bh_combined_{label}_osap.csv", index=False)
        print(f"\n=== cumulative BH, {label} ({len(full)} tests) — top 22 by LS q ===")
        print(full.sort_values("bh_q_ls").head(22)[
            ["batch", "signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))
        print(f"--- {label}: LS q < 0.05: {full[full.bh_q_ls < 0.05].signal.tolist()}")
        print(f"--- {label}: IC q < 0.05: {full[full.bh_q_ic < 0.05].signal.tolist()}")
        print(f"--- {label}: exp23 rows, LS q: "
              + ", ".join(f"{r.signal} {r.bh_q_ls:.4f}" for r in full[full.batch == 'exp23'].itertuples()))
    print("\nwrote data/exp23_bh_combined_{add,replace}.csv (+ _osap)")


if __name__ == "__main__":
    main()
