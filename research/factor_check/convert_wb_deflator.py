"""Convert the World Bank GDP deflator download (indicator NY.GDP.DEFL.ZS, China) into one numeric table
for exp30 (the OSAP OrgCap signal deflates SG&A with the US GNP deflator; this is the Chinese analogue).

Standard library only, run in isolated mode:

    python -I convert_wb_deflator.py data9/raw_wb_gdp_deflator/wb_gdp_deflator_CHN.json data9/cn_gdp_deflator.csv

The input is the JSON returned by
https://api.worldbank.org/v2/country/CHN/indicator/NY.GDP.DEFL.ZS?format=json&per_page=100
([metadata, rows]); nothing in it is executed, only the year and the number are read. Output columns:
year (ascending), gdp_deflator (index, 2020 = 100). Years with a null value are skipped.
"""

from __future__ import annotations

import csv
import json
import sys

INDICATOR = "NY.GDP.DEFL.ZS"
COUNTRY = "CHN"


def main() -> None:
    src, dst = sys.argv[1:3]
    with open(src, encoding="utf-8") as fh:
        doc = json.load(fh)
    if not (isinstance(doc, list) and len(doc) == 2 and isinstance(doc[0], dict) and isinstance(doc[1], list)):
        raise SystemExit(f"{src}: unexpected structure (expected [metadata, rows])")
    meta, rows = doc
    out: dict[int, float] = {}
    for r in rows:
        if r.get("indicator", {}).get("id") != INDICATOR or r.get("countryiso3code") != COUNTRY:
            raise SystemExit(f"{src}: unexpected indicator / country: {r.get('indicator')} {r.get('countryiso3code')}")
        year, value = str(r.get("date", "")), r.get("value")
        if not (len(year) == 4 and year.isdigit()) or value is None:
            continue
        y = int(year)
        if y in out:
            raise SystemExit(f"{src}: duplicate year {y}")
        out[y] = float(value)
    if not out:
        raise SystemExit(f"{src}: no usable observations")
    with open(dst, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["year", "gdp_deflator"])
        for y in sorted(out):
            w.writerow([y, f"{out[y]:.6f}"])
    print(f"{INDICATOR} {COUNTRY}: {len(out)} years {min(out)}..{max(out)} (lastupdated {meta.get('lastupdated')}) "
          f"-> {dst}")


if __name__ == "__main__":
    main()
