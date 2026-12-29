"""Experiment 28c (2026-12-29): cumulative BH with the exp28 13F signals.

Two cumulative families, both extending the lists written by exp26_bh_combined.py:
  add      data/exp26_bh_combined_add.csv      (105 tests) + 5 = 110
  replace  data/exp26_bh_combined_replace.csv  (102 tests) + 5 = 107
(exp28 has no processed form, so nothing is replaced; "replace" simply starts from the list in which the
MomSeason06YrPlus raw row is replaced by its processed form.)

The 5 are the exp28 OSAP family signals counted by exp28_osap_13f.py (the 6 minus RIO_Disp, which has no
evaluated month). The checks (DelBreadth_q / _all / _fund, RIO_*_6type / _all / _full / _nolag, RIO_only,
IO_level, IO_ShortInterest_p95) are not counted. As in earlier batches, the OSAP-only variants drop the two
robustness rows TotalAccruals_CF and ChAssetTurnover_TA.

Usage: python exp28_bh_combined.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
ROBUST = ["TotalAccruals_CF", "ChAssetTurnover_TA"]


def bh(t) -> pd.Series:
    t = pd.Series(t).astype(float)
    return pd.Series(false_discovery_control(2 * norm.sf(t.abs())), index=t.index)


def main() -> None:
    facts = json.loads((HERE / "data" / "exp28_facts.json").read_text(encoding="utf-8"))
    expected = facts["counted_bh"]
    L = pd.read_csv(HERE / "data" / "exp28_bh_ls.csv").set_index("signal")
    C = pd.read_csv(HERE / "data" / "exp28_bh_ic.csv").set_index("signal")
    assert sorted(L.index) == sorted(expected), f"exp28_bh_ls.csv is not the counted family: {sorted(L.index)}"
    assert sorted(C.index) == sorted(expected), f"exp28_bh_ic.csv is not the counted family: {sorted(C.index)}"
    L, C = L.reindex(expected), C.reindex(expected)
    new = pd.DataFrame({"batch": "exp28", "signal": expected, "ls": L.ls.to_numpy(),
                        "ls_t": L.ls_t.to_numpy(), "ic": C.ic.to_numpy(), "ic_t": C.ic_t.to_numpy()})

    b = new.copy()
    b["bh_q_ls"], b["bh_q_ic"] = bh(b.ls_t), bh(b.ic_t)
    new_plain = new.copy()      # the rows without q values, for the cumulative concat

    pd.set_option("display.width", 200)
    print(f"=== exp28: full all_ew LS / IC t, batch-of-{len(expected)} BH q ===")
    print(b[["signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))

    sizes = {"add": 110, "replace": 107}
    for label, src in (("add", "exp26_bh_combined_add.csv"), ("replace", "exp26_bh_combined_replace.csv")):
        base = pd.read_csv(HERE / "data" / src)
        base = base.drop(columns=[c for c in ("bh_q_ls", "bh_q_ic") if c in base.columns])
        assert len(base) == sizes[label] - len(expected), f"{label}: base has {len(base)} rows"
        full = pd.concat([base, new_plain], ignore_index=True)
        assert len(full) == sizes[label], f"{label}: {len(full)} rows, expected {sizes[label]}"
        full["bh_q_ls"], full["bh_q_ic"] = bh(full.ls_t), bh(full.ic_t)
        full.to_csv(HERE / "data" / f"exp28_bh_combined_{label}.csv", index=False)
        osap = full[~full.signal.isin(ROBUST)].copy()
        osap["bh_q_ls"], osap["bh_q_ic"] = bh(osap.ls_t), bh(osap.ic_t)
        osap.to_csv(HERE / "data" / f"exp28_bh_combined_{label}_osap.csv", index=False)
        print(f"\n=== cumulative BH, {label} ({len(full)} tests, {len(osap)} OSAP-only) — top 20 by LS q ===")
        print(full.sort_values("bh_q_ls").head(20)[
            ["batch", "signal", "ls", "ls_t", "bh_q_ls", "ic", "ic_t", "bh_q_ic"]].round(4).to_string(index=False))
        print(f"--- {label}: LS q < 0.05: {full[full.bh_q_ls < 0.05].signal.tolist()}")
        print(f"--- {label}: IC q < 0.05: {full[full.bh_q_ic < 0.05].signal.tolist()}")
        print(f"--- {label}: exp28 rows, LS q / IC q: "
              + ", ".join(f"{r.signal} {r.bh_q_ls:.4f} / {r.bh_q_ic:.4f}" for r in full[full.batch == 'exp28'].itertuples()))
    print("\nwrote data/exp28_bh_combined_{add,replace}.csv (+ _osap)")


if __name__ == "__main__":
    main()
