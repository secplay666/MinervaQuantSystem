"""Convert the two FRED downloads (VXOCLS = CBOE S&P 100 volatility index, VIXCLS = CBOE S&P 500 volatility
index) into one numeric table for exp29. Standard library only, run in isolated mode:

    python -I convert_fred.py data6/raw_vxo/VXOCLS.csv data6/raw_vix/VIXCLS.csv data6/vix_daily.csv

Each input is a two-column CSV (observation_date, value) with empty cells on market holidays. Output columns:
date (YYYY-MM-DD, ascending), vxo, vix (empty when the series has no value on that date). The inputs are
third-party downloads: nothing in them is executed, only the date and the number are read.
"""
from __future__ import annotations

import csv
import sys


def read(path: str, column: str) -> dict[str, float]:
    out: dict[str, float] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            d, v = row["observation_date"].strip(), row[column].strip()
            if len(d) != 10 or v in ("", "."):
                continue
            if d in out:
                raise SystemExit(f"{path}: duplicate date {d}")
            out[d] = float(v)
    return out


def main() -> None:
    vxo_path, vix_path, out_path = sys.argv[1:4]
    vxo, vix = read(vxo_path, "VXOCLS"), read(vix_path, "VIXCLS")
    dates = sorted(set(vxo) | set(vix))
    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "vxo", "vix"])
        for d in dates:
            w.writerow([d, vxo.get(d, ""), vix.get(d, "")])
    print(f"vxo {len(vxo)} obs {min(vxo)}..{max(vxo)} | vix {len(vix)} obs {min(vix)}..{max(vix)} | "
          f"wrote {len(dates)} rows to {out_path}")


if __name__ == "__main__":
    main()
